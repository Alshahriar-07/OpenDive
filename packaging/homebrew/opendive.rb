# Homebrew cask template, filled at release: the Release workflow sets `version`
# and `sha256` (the SHA-256 of OpenDive-macOS.dmg as listed in SHA256SUMS) and
# attaches the filled opendive.rb to the release. The zero placeholder below
# never matches a real download, so an unfilled cask fails closed.
cask "opendive" do
  version "0.0.0"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"

  url "https://github.com/walidboulanouar/opendive/releases/download/v#{version}/OpenDive-macOS.dmg",
      verified: "github.com/walidboulanouar/opendive/"
  name "OpenDive"
  desc "Open-source voice and screen agent that clicks and types in your apps"
  homepage "https://opendive.run/"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: ">= :sonoma"

  app "OpenDive.app"

  zap trash: [
    "~/.config/opendive",
    "~/.opendive",
    "~/Library/Application Support/OpenDive",
    "~/Library/Logs/OpenDive",
    "~/Library/Preferences/ai.opendive.app.plist",
  ]

  caveats <<~EOS
    OpenDive is not notarized yet. The first time you open it, macOS blocks it:
    open System Settings > Privacy & Security and click Open Anyway.
  EOS
end
