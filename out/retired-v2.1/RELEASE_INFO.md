# OpenDive v2.1.0 build check

Release date: 19 December 2026

This directory contains a build-checked v2.1.0 WPF installer executable. The full staged application payload was not available locally, so this executable must not be presented as a complete installable release artifact.

## Verified build

- `Opendive-v2.1-Installer-build-checked.exe` — WPF installer project published successfully for `win-x64` as a self-contained single file.
- SHA-256: `127a4d00d49bf2e064bda50341e3e34f46957f0ac2676c023c6a43416ac81aac`.
- The executable is payload-less and should not be used to install or uninstall a real release.

## Not completed

- The embeddable Python / brain / Rust staged payload was not completed in this local session.
- `Opendive.zip` was not embedded in the copied build.
- MSI/bundle/portable release artifacts were not copied here.
- No artifacts were signed, uploaded or published.

## Local build command

```powershell
dotnet publish clients/windows/installer-wizard/OpendiveInstaller.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -p:Version=2.1.0 -o out/v2.1-wizard
```
