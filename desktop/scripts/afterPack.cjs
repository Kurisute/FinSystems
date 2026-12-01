const { execFileSync } = require("child_process");
const path = require("path");

/**
 * electron-builder afterPack hook:
 * Ensures macOS .app bundles (including embedded PyInstaller binaries in Resources/backend-dist)
 * receive a valid deep ad-hoc signature when no paid Apple Developer certificate is configured,
 * preventing Apple Silicon from rejecting the bundle with "code has no resources / damaged".
 */
exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== "darwin") {
    return;
  }

  const appName = context.packager.appInfo.productFilename;
  const appPath = path.join(context.appOutDir, `${appName}.app`);

  console.log(`[afterPack] Applying deep ad-hoc codesign to: ${appPath}`);
  execFileSync("codesign", ["--force", "--deep", "--sign", "-", appPath], {
    stdio: "inherit",
  });

  console.log(`[afterPack] Verifying ad-hoc signature integrity...`);
  execFileSync("codesign", ["--verify", "--deep", "--strict", "--verbose=2", appPath], {
    stdio: "inherit",
  });
};
