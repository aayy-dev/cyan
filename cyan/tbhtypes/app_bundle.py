import os
import sys
import shutil
import tempfile
import plistlib
import subprocess
from glob import glob
from uuid import uuid4
from typing import Optional, Literal

from .executable import Executable
from .main_executable import MainExecutable
from .plist import Plist

class AppBundle:
  def __init__(self, path: str):
    self.path = path
    self.plist = Plist(f"{path}/Info.plist", path)

    self.executable = MainExecutable(
      f"{path}/{self.plist['CFBundleExecutable']}",
      path
    )

    self.cached_executables: Optional[list[str]] = None

  def remove(self, *names: str) -> bool:
    existed = False

    for name in names:
      if self.path in name:  # i do this in `remove_encrypted_extensions()`
        path = name
      else:
        path = f"{self.path}/{name}"

      if not os.path.exists(path):
        continue

      try:
        shutil.rmtree(path)
      except NotADirectoryError:
        os.remove(path)

      existed = True

    return existed

  def remove_watch_apps(self) -> None:
    if self.remove("Watch", "WatchKit", "com.apple.WatchPlaceholder"):
      print("[*] removed watch app")
    else:
      print("[?] watch app not present")

  def get_executables(self) -> list[str]:
    return sum((
        glob(f"{self.path}/**/*.dylib", recursive=True),
        glob(f"{self.path}/**/*.appex", recursive=True),
        glob(f"{self.path}/**/*.framework", recursive=True)
    ), [])  # type: ignore

  def get_all_appex(self) -> list[str]:
    return (
        glob(f"{self.path}/Extensions/*.appex")
        + glob(f"{self.path}/PlugIns/*.appex")
    )

  def mass_operate(self, op: str, func: Literal["fakesign", "thin"]) -> None:
    # this works since we call this after injecting
    if self.cached_executables is None:
      self.cached_executables = self.get_executables()

    if getattr(self.executable, func)():
      count = 1
    else:
      count = 0

    for ts in self.cached_executables:
      if ts.endswith(".dylib"):
        call = getattr(Executable(ts), func)()
      else:
        pl = Plist(f"{ts}/Info.plist")
        call = getattr(Executable(f"{ts}/{pl['CFBundleExecutable']}"), func)()

      if call:
        count += 1

    print(f"[*] {op} \033[96m{count}\033[0m item(s)")

  def fakesign_all(self) -> None:
    self.mass_operate("fakesigned", "fakesign")

  def thin_all(self) -> None:
    self.mass_operate("thinned", "thin")

  def patch_sdk26_all(self) -> None:
    if self.cached_executables is None:
      self.cached_executables = self.get_executables()

    count = 1 if self.executable.patch_sdk26() else 0

    for ts in self.cached_executables:
      if ts.endswith(".dylib"):
        call = Executable(ts).patch_sdk26()
      else:
        pl = Plist(f"{ts}/Info.plist", None, False)
        if not pl.success:
          continue

        main_exec = pl["CFBundleExecutable"]
        if main_exec is None:
          continue

        call = Executable(f"{ts}/{main_exec}").patch_sdk26()

      if call:
        count += 1

    if count == 0:
      print("[?] no Mach-O SDK/build target values were patched")
    else:
      print(f"[*] patched SDK/build target in \033[96m{count}\033[0m item(s)")

  def remove_all_extensions(self) -> None:
    if self.remove("Extensions", "PlugIns"):
      print("[*] removed app extensions")
    else:
      print("[?] no app extensions")

  def remove_encrypted_extensions(self) -> None:
    removed: list[str] = []

    # a singular * is used to not detect watch apps
    for plugin in glob(f"{self.path}/*/*.appex"):
      bundle = AppBundle(plugin)
      if bundle.executable.is_encrypted():
        self.remove(plugin)
        removed.append(bundle.executable.bn)

    if len(removed) == 0:
      print("[?] no encrypted plugins")
    else:
      print("[*] removed encrypted plugins:", ", ".join(removed))

  def change_icon(self, path: str, tmpdir: str) -> None:
    try:
      from PIL import Image  # type: ignore
    except Exception:
      return print("[?] pillow is not installed, -k is not available")

    tmpath = f"{tmpdir}/icon.png"
    if not path.endswith(".png"):
      with Image.open(path) as img:
        img.save(tmpath, "PNG")
    else:
      shutil.copyfile(path, tmpath)

    uid = f"cyan_{uuid4().hex[:7]}a"  # can't have it end with a num
    i60 = f"{uid}60x60"
    i76 = f"{uid}76x76"

    with Image.open(tmpath) as img:
      img.resize((120, 120)).save(f"{self.path}/{i60}@2x.png", "PNG")
      img.resize((152, 152)).save(f"{self.path}/{i76}@2x~ipad.png", "PNG")

    if "CFBundleIcons" not in self.plist:
      self.plist["CFBundleIcons"] = {}
    if "CFBundleIcons~ipad" not in self.plist:
      self.plist["CFBundleIcons~ipad"] = {}

    self.plist["CFBundleIcons"] = self.plist["CFBundleIcons"] | {
      "CFBundlePrimaryIcon": {
        "CFBundleIconFiles": [i60],
        "CFBundleIconName": uid
      }
    }
    self.plist["CFBundleIcons~ipad"] = self.plist["CFBundleIcons~ipad"] | {
      "CFBundlePrimaryIcon": {
        "CFBundleIconFiles": [i60, i76],
        "CFBundleIconName": uid
      }
    }

    self.plist.save()
    print("[*] updated app icon")

  def inject_all_extensions(
    self,
    tweaks: dict[str, str],
    tmpdir: str,
    inject_to_path: bool,
    inject_all: bool,
    no_sign: bool = False
  ) -> None:
    # always inject into the main binary first (default behavior)
    self.executable.inject(tweaks, tmpdir, inject_to_path, no_sign)

    if not inject_all:
      return

    appex_list = self.get_all_appex()
    if not appex_list:
      print("[?] no app extensions found for -a")
      return

    for appex_path in appex_list:
      self._inject_into_extension(appex_path, tweaks, inject_to_path, no_sign)

  def _inject_into_extension(
    self,
    appex_path: str,
    tweaks: dict[str, str],
    inject_to_path: bool,
    no_sign: bool = False
  ) -> None:
    appex_name = os.path.basename(appex_path)

    try:
      ext_bundle = AppBundle(appex_path)
    except Exception:
      print(f"[?] skipping {appex_name}: couldn't read Info.plist")
      return

    if ext_bundle.executable.is_encrypted():
      print(f"[?] skipping {appex_name}: encrypted")
      return

    # only dylibs are injected into extensions (not frameworks/debs/appex)
    dylibs_to_inject = {k: v for k, v in tweaks.items() if k.endswith(".dylib")}
    if not dylibs_to_inject:
      return

    ent_path = f"{appex_path}/cyan.entitlements"
    has_entitlements = ext_bundle.executable.write_entitlements(ent_path)
    ext_bundle.executable.remove_signature()

    for dylib_name in dylibs_to_inject:
      if inject_to_path:
        # dylib sits at the app root; an extension is two levels deeper
        ext_bundle.executable.inj_func(f"@executable_path/../../{dylib_name}")
      else:
        ext_bundle.executable.inj_func(f"@rpath/{dylib_name}")

    if ext_bundle.executable.inj is not None:
      ext_bundle.executable.inj.write(ext_bundle.executable.path)

    if has_entitlements and not no_sign:
      ext_bundle.executable.sign_with_entitlements(ent_path)

    print(f"[*] injected into extension: {appex_name}")

  def codesign_all(
    self,
    identity: str,
    profile: Optional[str] = None,
    entitlements: Optional[str] = None,
    keychain: Optional[str] = None
  ) -> None:
    if sys.platform != "darwin":
      sys.exit("[!] --sign-identity requires macOS (codesign is Apple-only)")

    # embed the provisioning profile
    if profile is not None:
      shutil.copy2(profile, f"{self.path}/embedded.mobileprovision")
      print("[*] embedded provisioning profile")

    # strip intermediate entitlement files so they aren't sealed into the bundle
    for stray in ("cyan.entitlements", "cyan-signing.entitlements"):
      p = f"{self.path}/{stray}"
      if os.path.isfile(p):
        os.remove(p)

    # resolve entitlements: explicit file, otherwise extracted from the profile
    ent = entitlements
    tmp_ent: Optional[str] = None
    if ent is None and profile is not None:
      tmp_ent = self._entitlements_from_profile(profile)
      ent = tmp_ent

    if ent is None:
      print("[?] no entitlements (no --signing-entitlements and none in profile)")

    base = ["codesign", "--force", "--timestamp=none"]
    if keychain is not None:
      base += ["--keychain", keychain]

    # sign every nested Mach-O deepest-first, then the app bundle last
    nested = sorted(
      set(self.get_executables()),
      key=lambda p: p.count("/"),
      reverse=True
    )

    signed = 0
    for item in nested:
      if subprocess.run(
        base + ["--sign", identity, item],
        capture_output=True
      ).returncode == 0:
        signed += 1
      else:
        print(f"[!] failed to sign {os.path.basename(item)}")

    cmd = list(base) + ["--sign", identity]
    if ent is not None:
      cmd += ["--entitlements", ent]
    cmd.append(self.path)

    if subprocess.run(cmd, capture_output=True).returncode != 0:
      sys.exit("[!] failed to sign the app bundle")

    if tmp_ent is not None and os.path.isfile(tmp_ent):
      os.remove(tmp_ent)

    print(f"[*] real-signed \033[96m{signed + 1}\033[0m item(s) as \"{identity}\"")

    verify = subprocess.run(
      ["codesign", "--verify", "--deep", "--strict", self.path],
      capture_output=True, text=True
    )
    if verify.returncode == 0:
      print("[*] signature verified")
    else:
      print(f"[!] signature verification warning:\n{verify.stderr.strip()}")

  def _entitlements_from_profile(self, profile: str) -> Optional[str]:
    proc = subprocess.run(
      ["security", "cms", "-D", "-i", profile],
      capture_output=True
    )
    if proc.returncode != 0:
      print("[!] couldn't decode provisioning profile for entitlements")
      return None

    try:
      ent = plistlib.loads(proc.stdout)["Entitlements"]
    except Exception:
      print("[!] provisioning profile has no Entitlements dict")
      return None

    # write OUTSIDE the bundle so removing it later can't break the code seal
    fd, out = tempfile.mkstemp(suffix=".entitlements")
    with os.fdopen(fd, "wb") as f:
      plistlib.dump(ent, f)

    return out

