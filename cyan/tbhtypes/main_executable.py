import os
import sys
import shutil
import subprocess
from typing import Optional

try:
  import lief  # type: ignore
except Exception:
  pass

from cyan import tbhutils
from .executable import Executable

class MainExecutable(Executable):
  def __init__(self, path: str, bundle_path: str):
    super().__init__(path)
    self.bundle_path = bundle_path

    self.inj: Optional = None  # type: ignore
    self.spelled: dict[str, str] = {}  # our name -> the app's, if only casing differs

    if os.path.isfile(self.idylib):
      self.inj_func = self.idyl_inject
    else:
      self.inj_func = self.lief_inject

  def inject(
      self, tweaks: dict[str, str], tmpdir: str,
      inject_to_path: bool = False, no_sign: bool = False
  ) -> None:
    ENT_PATH = f"{self.bundle_path}/cyan.entitlements"
    PLUGINS_DIR = f"{self.bundle_path}/PlugIns"
    FRAMEWORKS_DIR = f"{self.bundle_path}/Frameworks"
    has_entitlements = self.write_entitlements(ENT_PATH)

    # iirc, injecting doesnt work (sometimes) if the file is signed
    self.remove_signature()

    if any(t.endswith(".appex") for t in tweaks):
      os.makedirs(PLUGINS_DIR, exist_ok=True)

    if any(
        t.endswith(k)
        for t in tweaks
        for k in (".deb", ".dylib", ".framework")
    ):
      os.makedirs(FRAMEWORKS_DIR, exist_ok=True)
      # some apps really dont have this lol; also de-dupes if already present
      self.ensure_single_rpath("@executable_path/Frameworks")

    # `extract_deb()` will modify `tweaks`, which is why we make a copy
    cwd = os.getcwd()
    for bn, path in dict(tweaks).items():
      if bn.endswith(".deb"):
        tbhutils.extract_deb(path, tweaks, tmpdir)
        continue
    os.chdir(cwd)  # i fucking hate jailbroken iOS utils.

    needed: set[str] = set()

    # inject/fix user things
    for bn, path in tweaks.items():
      if os.path.islink(path):
        continue  # symlinks can potentially have some security implications

      if bn.endswith(".appex"):
        fpath = f"{PLUGINS_DIR}/{bn}"
        existed = tbhutils.delete_if_exists(fpath, bn)
        shutil.copytree(path, fpath, symlinks=True)
        location = "PlugIns/"
      elif bn.endswith(".dylib"):
        path = shutil.copy2(path, tmpdir)

        e = Executable(path)
        e.fix_common_dependencies(needed)
        e.fix_dependencies(tweaks, inject_to_path)

        if inject_to_path:
          fpath = f"{self.bundle_path}/{bn}"
          existed = tbhutils.delete_if_exists(fpath, bn)
          self.inj_func(f"@executable_path/{bn}")
          shutil.move(path, self.bundle_path)
          location = "@executable_path/"
        else:
          fpath = f"{FRAMEWORKS_DIR}/{bn}"
          existed = tbhutils.delete_if_exists(fpath, bn)
          self.inj_func(f"@rpath/{bn}")
          shutil.move(path, FRAMEWORKS_DIR)
          location = "Frameworks/"
      elif bn.endswith(".framework"):
        if inject_to_path:
          fpath = f"{self.bundle_path}/{bn}"
          existed = tbhutils.delete_if_exists(fpath, bn)
          self.inj_func(f"@executable_path/{bn}/{bn[:-10]}")
          shutil.copytree(path, fpath, symlinks=True)
          location = "@executable_path/"
        else:
          fpath = f"{FRAMEWORKS_DIR}/{bn}"
          existed = tbhutils.delete_if_exists(fpath, bn)
          self.inj_func(f"@rpath/{bn}/{bn[:-10]}")
          shutil.copytree(path, fpath, symlinks=True)
          location = "Frameworks/"
      else:
        fpath = f"{self.bundle_path}/{bn}"
        existed = tbhutils.delete_if_exists(fpath, bn)
        try:
          shutil.copytree(path, fpath, symlinks=True)
        except NotADirectoryError:
          shutil.copy2(path, self.bundle_path)
        location = "@executable_path/"

      if not existed:
        print(f"[*] injected {bn} -> {location}")

    for ours, theirs in self.spelled.items():
      os.rename(f"{FRAMEWORKS_DIR}/{ours}", f"{FRAMEWORKS_DIR}/{theirs}")
      for bn in tweaks:
        name = self.spelled.get(bn, bn)
        lib = f"{FRAMEWORKS_DIR}/{name}"
        if bn.endswith(".framework"):
          lib += f"/{bn[:-10]}"
        if bn.endswith((".dylib", ".framework")) and os.path.isfile(lib):
          Executable(lib).change_dependency(f"@rpath/{ours}", f"@rpath/{theirs}")
      print(f"[*] {ours} is called {theirs} in this app")

    # orion has a *weak* dependency to substrate,
    # but will still crash without it. nice !!!!!!!!!!!
    ## edit: actually, maybe this is in case someone uses Internal backend?
    ## someone test it pls!!!
    if "orion." in needed:
      needed.add("substrate.")

    for missing in needed:
      real = self.common[missing]["name"]  # e.g. "Orion.framework"
      ip = f"{FRAMEWORKS_DIR}/{real}"
      existed = tbhutils.delete_if_exists(ip, real)
      shutil.copytree(f"{self.install_dir}/extras/{real}", ip)

      if not existed:
        print(f"[*] auto-injected {real}")

    # FINALLY !!
    if self.inj is not None:  # type: ignore
      self.inj.write(self.path)  # type: ignore

    if has_entitlements and not no_sign:
      self.sign_with_entitlements(ENT_PATH)
      print("[*] restored entitlements")
    elif no_sign:
      print("[?] --no-sign: left main binary unsigned (sign it elsewhere)")

  def write_entitlements(self, output: str) -> bool:
    with open(output, "wb") as entf:
      proc = subprocess.run(
        [self.ldid, "-e", self.path],
        capture_output=True
      )

      entf.write(proc.stdout)

    return os.path.getsize(output) > 0

  def merge_entitlements(self, entitlements: str) -> None:
    if self.sign_with_entitlements(entitlements):
      print("[*] merged new entitlements")
    else:
      print("[!] failed to merge new entitlements, are they valid?")

  def sign_with_entitlements(self, entitlements: str) -> bool:
    return subprocess.run([
      self.ldid,
      f"-S{entitlements}", "-M", "-Cadhoc",
      f"-Q{self.install_dir}/extras/zero.requirements",
      self.path
    ]).returncode == 0

  @staticmethod
  def in_frameworks(cmd: str) -> Optional[str]:
    """What a load command names in the app's Frameworks folder, if it does.
    The main program can say that in three ways."""
    for start in (
        "@rpath/", "@executable_path/Frameworks/", "@loader_path/Frameworks/"
    ):
      if cmd.startswith(start):
        return cmd[len(start):]
    return None

  def loads_already(self, cmd: str) -> bool:
    """Whether the app has this load command from an earlier injection.

    Its file was just replaced, so there is nothing left to do. A second
    command for the same library stops the app at launch on iOS 27
    ("duplicate linked dylib"). The same library from another place would be
    loaded twice, which no tweak expects.
    """
    name = os.path.basename(cmd)
    ours = self.in_frameworks(cmd)
    out = subprocess.run(
      [self.otool, "-L", self.path], capture_output=True, text=True
    ).stdout
    found = False
    # not get_dependencies(): it skips the first one, which is an id only in
    # a library
    deps = [l.split(" (")[0].strip() for l in out.splitlines()[1:]]
    exact = any(d == cmd or ours and self.in_frameworks(d) == ours for d in deps)
    for dep in deps:
      theirs = self.in_frameworks(dep)
      if dep == cmd or ours and theirs == ours:
        found = True
      elif ours and theirs and theirs.lower() == ours.lower():
        # a Mac's disk takes both for one file, an iPhone's doesn't. Its
        # extensions may use the app's name too, so that one stays; but a
        # framework's name is also in its Info.plist. An app that loads both
        # names needs the exact one; the other never worked on an iPhone
        if exact:
          continue
        if "/" in ours or self.spelled.setdefault(ours, theirs) != theirs:
          self.change_dependency(dep, cmd)
        found = True
      elif dep.startswith("@") and os.path.basename(dep).lower() == name.lower():
        sys.exit(f"[!] the app already loads {name} from another place ({dep})")
    if found:
      print(f"[*] {name} is loaded already, replaced it")
    return found

  def lief_inject(self, cmd: str) -> None:
    if self.loads_already(cmd):
      return

    if self.inj is None:  # type: ignore
      try:
        lief.logging.disable()  # type: ignore
      except Exception:
        sys.exit("[!] did you forget to install lief?")

      self.inj = lief.parse(self.path)  # type: ignore

    try:
      self.inj.add(lief.MachO.DylibCommand.weak_lib(cmd))  # type: ignore
    except AttributeError:
      sys.exit("[!] couldn't add LC (lief), did you use a valid app?")

  def idyl_inject(self, cmd: str) -> None:
    if self.loads_already(cmd):
      return

    proc = subprocess.run(
      [
        self.idylib, "--weak", "--inplace", "--all-yes",
        cmd, self.path
      ], capture_output=True, text=True
    )

    if proc.returncode != 0:
      sys.exit(f"[!] couldn't add LC (insert_dylib), error:\n{proc.stderr}")

