# pyzule-rw / cyan

a rewrite of [pyzule](https://github.com/asdfzxcvbn/pyzule) that doesn't (completely) suck !!

wouldn't a go rewrite be really cool? (or in rust or something, adding features to this makes me realize PYTHONM FUCKING SUCKS SOMEONE PLEASE REWRITE IN LIKE ANY COMPILED AND STATICALLY TYPED LANGUAGE PLEASE!!!!!!!

## features

you can open an issue to request a feature :D !! also see my [recommended flags](https://github.com/asdfzxcvbn/pyzule-rw/wiki/recommended-flags)

- generate and use shareable .cyan files to configure IPAs!
- inject deb, dylib, framework, bundle, and appex files/folders
- automatically fix dependencies on CydiaSubstrate **(cyan uses [ElleKit](https://github.com/evelyneee/ellekit/)!)**, Cephei*, and Orion
- copy any unknown file/folder types to app root
- change app name, version, bundle id, and minimum os version
- remove UISupportedDevices
- remove watch app
- change the app icon
- fakesign the output ipa/tipa/app
- merge a plist into the app's existing Info.plist
- add custom entitlements to the main executable
- thin all binaries to arm64, it can LARGELY reduce app size sometimes!
- remove all app extensions (or just encrypted ones!)
- inject dylibs into `@executable_path` instead of `Frameworks` (`-p`)
- also inject dylibs into every app extension (`-a`)
- limit common-dependency auto-injection to CydiaSubstrate only (`-j`)
- force Liquid Glass / iOS 26 build target + SDK metadata (`-gl`)
- **real codesigning** with a paid Apple certificate for stock sideloading (`--sign-identity`)

## this combined fork

upstream cyan only fakesigns, so its install targets are trollstore/jailbreak.
this fork curates the genuinely-general improvements from the active forks into
isolated commits on top of upstream `main`, and adds a **real-signing** path so
one tool covers both worlds:

- **default (fakesign)** → trollstore / jailbreak
- **`--sign-identity "Apple Development: ..."` (+ `-P profile.mobileprovision`)** → normal sideload on a stock device with an Apple developer account (macOS only — `codesign` is Apple-only)

entitlements are taken from `--signing-entitlements` if given, otherwise
extracted from the embedded provisioning profile. every nested Mach-O is signed
deepest-first, then the app bundle, then verified with `codesign --verify --deep --strict`.

picked changes (feature only; version bumps / wiki-URL rewrites dropped):

- [b1atant/blunt-rw](https://github.com/b1atant/blunt-rw): `-p`, `-a`, plist DOCTYPE + error-message fixes
- [SpotCompiled/pyzule-rw](https://github.com/SpotCompiled/pyzule-rw): single-rpath de-dup, `-gl`/`--ios26`
- [yodaluca23/pyzule-rw](https://github.com/yodaluca23/pyzule-rw): `-j`/`--substrate-only` (placement corrected to run before injection)

## install instructions

cyan supports **linux, macOS, WSL, and jailbroken iOS!** all either x86_64 or arm64/aarch64 !!

first, make sure you have [ar](https://command-not-found.com/ar) and [tar](https://command-not-found.com/tar) installed

also obviously install python, version 3.9 or greater is required

the `zip` and `unzip` commands are *optional* dependencies, they may [fix issues when extracting certain IPAs with chinese characters](https://github.com/asdfzxcvbn/pyzule-rw/wiki/file-does-not-exist-(executable)-%3F), etc

<details>
<summary><b>linux/WSL/macOS instructions</b></summary>
<br/>
<ol>
  <li>install <a href="https://github.com/pypa/pipx?tab=readme-ov-file#install-pipx">pipx</a></li>
  <li>install OR update cyan: <code>pipx install --force https://github.com/asdfzxcvbn/pyzule-rw/archive/main.zip</code></li>
  <li><b>if you want to inject dylibs ON AARCH64 LINUX</b>: <code>pipx inject cyan lief</code></li>
  <li><b>if you want to change app icons (iOS NOT supported)</b>: <code>pipx inject cyan Pillow</code></li>
</ol>
</details>

<details>
<summary><b>jailbroken iOS instructions / automated environment (github workflow, etc)</b></summary>
<br/>
<ol>
  <li>install OR update cyan: <code>pip install --force-reinstall https://github.com/asdfzxcvbn/pyzule-rw/archive/main.zip</code></li>
</ol>
</details>

## making cyan files

cyan comes bundled with the `cgen` command, which lets you generate `.cyan` files to pass to `-z`/`--cyan` !

## acknowledgements

- [Al4ise](https://github.com/Al4ise) for the original [Azule](https://github.com/Al4ise/Azule)
- [lief-project](https://github.com/lief-project) for [LIEF](https://github.com/lief-project/LIEF)
- [tyilo](https://github.com/tyilo) for [insert_dylib](https://github.com/tyilo/insert_dylib/) (macOS/iOS)
- [LeanVel](https://github.com/LeanVel) for [insert_dylib](https://github.com/LeanVel/insert_dylib) (linux)

