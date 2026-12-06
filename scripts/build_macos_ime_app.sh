#!/usr/bin/env bash
set -e

APP_NAME="IRUMIME"
PROJECT_DIR="$(pwd)"
BUILD_DIR="build/${APP_NAME}.app/Contents"
INSTALL_DIR="${HOME}/Library/Input Methods/${APP_NAME}.app"
mkdir -p "${BUILD_DIR}/MacOS" "${BUILD_DIR}/Resources" "${BUILD_DIR}/Resources/Base.lproj" "${BUILD_DIR}/Resources/ja.lproj" "${BUILD_DIR}/Resources/en.lproj"

# 0. ローカライズ済み表示名 (InfoPlist.strings) & くり抜き型 "IR" アイコン (macOSテンプレート透過仕様)
cat << 'STRINGS' > "${BUILD_DIR}/Resources/ja.lproj/InfoPlist.strings"
"CFBundleName" = "IRUMIME";
"CFBundleDisplayName" = "IRUMIME";
"com.irumi.inputmethod.IRUMIME.Modeless" = "IRUMIME";
STRINGS
cp "${BUILD_DIR}/Resources/ja.lproj/InfoPlist.strings" "${BUILD_DIR}/Resources/en.lproj/InfoPlist.strings"
cp "${BUILD_DIR}/Resources/ja.lproj/InfoPlist.strings" "${BUILD_DIR}/Resources/Base.lproj/InfoPlist.strings"

swift -e '
import Cocoa
let ptSize = NSSize(width: 18, height: 18)
let pxW = 36, pxH = 36
let rep = NSBitmapImageRep(
    bitmapDataPlanes: nil,
    pixelsWide: pxW, pixelsHigh: pxH,
    bitsPerSample: 8, samplesPerPixel: 4,
    hasAlpha: true, isPlanar: false,
    colorSpaceName: .deviceRGB,
    bytesPerRow: 0, bitsPerPixel: 0
)!
rep.size = ptSize
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)

// 18x18pt 座標系の中央に "IR" の文字のみを描画 (枠なしテンプレート: macOS標準のインジケータと自然に馴染む)
let attrs: [NSAttributedString.Key: Any] = [
    .font: NSFont.systemFont(ofSize: 12.5, weight: .bold),
    .foregroundColor: NSColor.black
]
let str = NSAttributedString(string: "IR", attributes: attrs)
let sz = str.size()
str.draw(at: NSPoint(x: (18 - sz.width) / 2, y: (18 - sz.height) / 2))
NSGraphicsContext.restoreGraphicsState()

let img = NSImage(size: ptSize)
img.addRepresentation(rep)
img.isTemplate = true
if let tiff = img.tiffRepresentation {
    try? tiff.write(to: URL(fileURLWithPath: "'"${BUILD_DIR}/Resources/icon.tiff"'"))
}
'

# 1. Info.plist の生成 (macOS InputMethodKit 仕様)
cat << 'PLIST' > "${BUILD_DIR}/Info.plist"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>IRUMIME</string>
    <key>CFBundleIdentifier</key>
    <string>com.irumi.inputmethod.IRUMIME</string>
    <key>CFBundleName</key>
    <string>IRUMIME</string>
    <key>CFBundleDisplayName</key>
    <string>IRUMIME</string>
    <key>CFBundleDevelopmentRegion</key>
    <string>ja</string>
    <key>CFBundleIconFile</key>
    <string>icon.tiff</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>3.1</string>
    <key>CFBundleVersion</key>
    <string>310</string>
    <key>LSBackgroundOnly</key>
    <true/>
    <key>InputMethodConnectionName</key>
    <string>com.irumi.inputmethod.IRUMIME_Connection</string>
    <key>InputMethodServerControllerClass</key>
    <string>OnishiIMEController</string>
    <key>tsInputMethodIconFileKey</key>
    <string>icon.tiff</string>
    <key>ComponentInputModeDict</key>
    <dict>
        <key>tsInputModeListKey</key>
        <dict>
            <key>com.irumi.inputmethod.IRUMIME.Modeless</key>
            <dict>
                <key>TISInputSourceID</key>
                <string>com.irumi.inputmethod.IRUMIME.Modeless</string>
                <key>TISIntendedLanguage</key>
                <string>ja</string>
                <key>tsInputModeDefaultStateKey</key>
                <true/>
                <key>tsInputModeIsVisibleKey</key>
                <true/>
                <key>tsInputModeMenuIconFileKey</key>
                <string>icon.tiff</string>
                <key>tsInputModePaletteIconFileKey</key>
                <string>icon.tiff</string>
                <key>tsInputModePrimaryInScriptKey</key>
                <true/>
                <key>tsInputModeScriptKey</key>
                <string>smJapanese</string>
            </dict>
        </dict>
        <key>tsVisibleInputModeOrderedArrayKey</key>
        <array>
            <string>com.irumi.inputmethod.IRUMIME.Modeless</string>
        </array>
    </dict>
</dict>
</plist>
PLIST

# 2. Swift InputMethodKit コントローラ + カスタム候補ウィンドウ (ヘッダー英語プレビュー / 250msデバウンス / 矢印・Ctrl+B/F対応)
cat << 'SWIFT' > "build/main.swift"
import Cocoa
import InputMethodKit
import Carbon

// Unix Domain Socket クライアント (0.08ms 通信)
func queryOnishiDaemon(payload: [String: Any]) -> [String: Any]? {
    let fd = socket(AF_UNIX, SOCK_STREAM, 0)
    guard fd >= 0 else { return nil }
    defer { close(fd) }

    var tv = timeval(tv_sec: 3, tv_usec: 0)
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))

    var addr = sockaddr_un()
    addr.sun_family = sa_family_t(AF_UNIX)
    let path = "/tmp/onishi_ai_ime.sock"
    _ = path.withCString { cstr in
        strncpy(&addr.sun_path.0, cstr, MemoryLayout.size(ofValue: addr.sun_path) - 1)
    }

    let len = socklen_t(MemoryLayout<sockaddr_un>.size)
    let connected = withUnsafePointer(to: &addr) { ptr in
        ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
            connect(fd, sa, len)
        }
    }
    guard connected == 0 else { return nil }

    guard let data = try? JSONSerialization.data(withJSONObject: payload) else { return nil }
    _ = data.withUnsafeBytes { buf in
        send(fd, buf.baseAddress, buf.count, 0)
    }

    var buffer = [UInt8](repeating: 0, count: 16384)
    let n = recv(fd, &buffer, buffer.count, 0)
    guard n > 0 else { return nil }
    let respData = Data(buffer[0..<n])
    return (try? JSONSerialization.jsonObject(with: respData)) as? [String: Any]
}

// =====================================================================
// カスタム候補ウィンドウ (OS制約突破UI: ヘッダーに Tab 英語プレビューを表示)
// =====================================================================
class OnishiCandidateWindow {
    static let shared = OnishiCandidateWindow()

    private let panel: NSPanel
    private let stackView: NSStackView
    private let headerLabel: NSTextField
    private var rowLabels: [NSTextField] = []

    private init() {
        panel = NSPanel(
            contentRect: NSRect(x: 0, y: 0, width: 320, height: 140),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.level = .popUpMenu
        panel.isOpaque = false
        panel.backgroundColor = NSColor.clear
        panel.hasShadow = true
        panel.ignoresMouseEvents = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]

        let bg = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: 320, height: 140))
        bg.material = .hudWindow
        bg.blendingMode = .behindWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = 10
        bg.layer?.borderWidth = 1
        bg.layer?.borderColor = NSColor.white.withAlphaComponent(0.18).cgColor
        bg.autoresizingMask = [.width, .height]
        panel.contentView = bg

        headerLabel = NSTextField(labelWithString: "")
        headerLabel.font = NSFont.monospacedSystemFont(ofSize: 11.5, weight: .semibold)
        headerLabel.textColor = NSColor.systemCyan
        headerLabel.lineBreakMode = .byTruncatingTail
        headerLabel.maximumNumberOfLines = 1

        stackView = NSStackView()
        stackView.orientation = .vertical
        stackView.alignment = .leading
        stackView.spacing = 4
        stackView.edgeInsets = NSEdgeInsets(top: 8, left: 10, bottom: 8, right: 10)
        stackView.translatesAutoresizingMaskIntoConstraints = false
        bg.addSubview(stackView)

        NSLayoutConstraint.activate([
            stackView.leadingAnchor.constraint(equalTo: bg.leadingAnchor),
            stackView.trailingAnchor.constraint(equalTo: bg.trailingAnchor),
            stackView.topAnchor.constraint(equalTo: bg.topAnchor),
            stackView.bottomAnchor.constraint(equalTo: bg.bottomAnchor)
        ])
    }

    func update(candidates: [String], selectedIndex: Int, tabPreview: String, appTag: String, cursorRect: NSRect) {
        if candidates.isEmpty && tabPreview.isEmpty {
            hide()
            return
        }

        for v in stackView.arrangedSubviews {
            stackView.removeArrangedSubview(v)
            v.removeFromSuperview()
        }
        rowLabels.removeAll()

        // ヘッダー行: アプリタグ + Tab 英語変換/変数名プレビュー
        let tagShort = appTag.components(separatedBy: ":").first ?? "AI"
        if !tabPreview.isEmpty {
            headerLabel.stringValue = "[\(tagShort)] Tab ➔ \(tabPreview)"
        } else {
            headerLabel.stringValue = "[\(tagShort)] IRUMIME  (Space:候補 / Tab:英語)"
        }
        stackView.addArrangedSubview(headerLabel)

        let divider = NSBox()
        divider.boxType = .separator
        stackView.addArrangedSubview(divider)

        // 選択中の候補が常に表示範囲に入るようページング (最大9件表示)
        let pageSize = 9
        let pageStart = (selectedIndex / pageSize) * pageSize
        let pageEnd = min(candidates.count, pageStart + pageSize)
        let visibleCount = max(0, pageEnd - pageStart)
        for i in pageStart..<pageEnd {
            let isSelected = (i == selectedIndex)
            let prefix = isSelected ? "▶ \(i + 1). " : "   \(i + 1). "
            let lbl = NSTextField(labelWithString: prefix + candidates[i])
            lbl.font = NSFont.systemFont(ofSize: 13.5, weight: isSelected ? .bold : .regular)
            lbl.textColor = isSelected ? NSColor.white : NSColor.labelColor.withAlphaComponent(0.85)
            lbl.backgroundColor = isSelected ? NSColor.controlAccentColor.withAlphaComponent(0.45) : NSColor.clear
            lbl.drawsBackground = isSelected
            lbl.lineBreakMode = .byTruncatingTail
            lbl.maximumNumberOfLines = 1
            stackView.addArrangedSubview(lbl)
            rowLabels.append(lbl)
        }

        let contentHeight = CGFloat(38 + visibleCount * 22)
        let contentWidth: CGFloat = max(280, min(460, CGFloat((tabPreview.count + 16) * 8)))
        var x = cursorRect.origin.x
        var y = cursorRect.origin.y - contentHeight - 6

        // アプリが (0, 0) 付近の無効な座標を返した場合、マウスカーソル付近へフォールバック (画面左下固定を防止)
        if cursorRect.origin.x <= 2 && cursorRect.origin.y <= 2 {
            let mouse = NSEvent.mouseLocation
            x = mouse.x + 12
            y = mouse.y - contentHeight - 20
        }

        if let screen = NSScreen.main {
            let sf = screen.visibleFrame
            if x + contentWidth > sf.maxX { x = sf.maxX - contentWidth - 8 }
            if x < sf.minX { x = sf.minX + 8 }
            if y < sf.minY { y = cursorRect.origin.y + cursorRect.height + 6 }
        }

        panel.setFrame(NSRect(x: x, y: y, width: contentWidth, height: contentHeight), display: true)
        panel.orderFront(nil)
    }

    func hide() {
        panel.orderOut(nil)
    }
}

// =====================================================================
// ネイティブ ユーザー辞書登録・編集ウィンドウ (メニューバーから起動)
// =====================================================================
class OnishiUserDictWindowController: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    static let shared = OnishiUserDictWindowController()
    private let dictPath = "__PROJECT_DIR__/data/dicts/user_dictionary.json"
    private let pythonPath = "__PROJECT_DIR__/.venv/bin/python3"
    private let cliPath = "__PROJECT_DIR__/scripts/user_dict.py"

    private var window: NSWindow?
    private var readingField: NSTextField!
    private var wordField: NSTextField!
    private var statusLabel: NSTextField!
    private var tableView: NSTableView!
    private var entries: [(String, String)] = []

    func show() {
        if window == nil {
            buildWindow()
        }
        reloadEntries()
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    private func buildWindow() {
        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 420, height: 340),
            styleMask: [.titled, .closable],
            backing: .buffered,
            defer: false
        )
        win.title = "IRUMIME ユーザー辞書登録"
        win.center()
        win.isReleasedWhenClosed = false

        let content = NSView(frame: NSRect(x: 0, y: 0, width: 420, height: 340))
        win.contentView = content

        let lbl1 = NSTextField(labelWithString: "読み (ひらがな / ローマ字):")
        lbl1.frame = NSRect(x: 16, y: 300, width: 170, height: 20)
        content.addSubview(lbl1)

        readingField = NSTextField(frame: NSRect(x: 188, y: 298, width: 214, height: 24))
        readingField.placeholderString = "例: はると / haruto"
        content.addSubview(readingField)

        let lbl2 = NSTextField(labelWithString: "単語 (固有名詞 / 定型文):")
        lbl2.frame = NSRect(x: 16, y: 266, width: 170, height: 20)
        content.addSubview(lbl2)

        wordField = NSTextField(frame: NSRect(x: 188, y: 264, width: 214, height: 24))
        wordField.placeholderString = "例: 悠人"
        content.addSubview(wordField)

        let addBtn = NSButton(title: "登録 (即時反映)", target: self, action: #selector(onAddClicked))
        addBtn.frame = NSRect(x: 282, y: 226, width: 120, height: 28)
        addBtn.bezelStyle = .rounded
        addBtn.keyEquivalent = "\r"
        content.addSubview(addBtn)

        let delBtn = NSButton(title: "選択を削除", target: self, action: #selector(onDeleteClicked))
        delBtn.frame = NSRect(x: 16, y: 226, width: 100, height: 28)
        delBtn.bezelStyle = .rounded
        content.addSubview(delBtn)

        statusLabel = NSTextField(labelWithString: "")
        statusLabel.frame = NSRect(x: 124, y: 230, width: 152, height: 18)
        statusLabel.font = NSFont.systemFont(ofSize: 11)
        statusLabel.textColor = NSColor.systemGreen
        content.addSubview(statusLabel)

        let scroll = NSScrollView(frame: NSRect(x: 16, y: 16, width: 386, height: 200))
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder

        tableView = NSTableView(frame: scroll.bounds)
        let col1 = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("reading"))
        col1.title = "読み"
        col1.width = 140
        let col2 = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("word"))
        col2.title = "登録単語"
        col2.width = 220
        tableView.addTableColumn(col1)
        tableView.addTableColumn(col2)
        tableView.dataSource = self
        tableView.delegate = self
        scroll.documentView = tableView
        content.addSubview(scroll)

        window = win
    }

    private func reloadEntries() {
        entries.removeAll()
        if let data = try? Data(contentsOf: URL(fileURLWithPath: dictPath)),
           let dict = try? JSONSerialization.jsonObject(with: data) as? [String: [String]] {
            for k in dict.keys.sorted() {
                for w in dict[k] ?? [] {
                    entries.append((k, w))
                }
            }
        }
        tableView?.reloadData()
    }

    @objc private func onAddClicked() {
        let r = readingField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let w = wordField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !r.isEmpty, !w.isEmpty else {
            statusLabel.textColor = NSColor.systemRed
            statusLabel.stringValue = "読みと単語を入力してください"
            return
        }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonPath)
        proc.arguments = [cliPath, "add", r, w]
        try? proc.run()
        proc.waitUntilExit()
        readingField.stringValue = ""
        wordField.stringValue = ""
        statusLabel.textColor = NSColor.systemGreen
        statusLabel.stringValue = "✅ 登録しました！"
        reloadEntries()
    }

    @objc private func onDeleteClicked() {
        let row = tableView.selectedRow
        guard row >= 0, row < entries.count else { return }
        let (r, w) = entries[row]
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonPath)
        proc.arguments = [cliPath, "remove", r, w]
        try? proc.run()
        proc.waitUntilExit()
        statusLabel.textColor = NSColor.secondaryLabelColor
        statusLabel.stringValue = "🗑️ 削除しました"
        reloadEntries()
    }

    func numberOfRows(in tableView: NSTableView) -> Int { entries.count }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let id = tableColumn?.identifier ?? NSUserInterfaceItemIdentifier("cell")
        let text = (id.rawValue == "reading") ? entries[row].0 : entries[row].1
        let tf = NSTextField(labelWithString: text)
        tf.lineBreakMode = .byTruncatingTail
        return tf
    }
}

// =====================================================================
// InputMethodKit メインコントローラ
// =====================================================================
@objc(OnishiIMEController)
class OnishiIMEController: IMKInputController {
    private var rawBuffer: String = ""
    private var currentPreview: String = ""
    private var aiTop1: String = ""
    private var resolvedKana: String = ""
    private var isCodeFirstAscii: Bool = false
    private var candidates: [String] = []
    private var candidateIndex: Int = 0
    private var tabPreview: String = ""
    private var cursorOffset: Int = 0
    private var lastAction: String = "ENTER"
    private var leftContext: String = ""
    private var cachedAppTag: String = "CHAT:GENERAL"
    private static let modePrefKey = "IRUMIME_ManualModeOverride"

    // アプリ切替・入力ソース切替で IMKInputController が再生成されても設定を維持するため UserDefaults に永続化
    private var manualModeOverride: String? {
        get { UserDefaults.standard.string(forKey: Self.modePrefKey) }
        set {
            if let v = newValue {
                UserDefaults.standard.set(v, forKey: Self.modePrefKey)
            } else {
                UserDefaults.standard.removeObject(forKey: Self.modePrefKey)
            }
        }
    }

    private var effectiveAppTag: String {
        return manualModeOverride ?? cachedAppTag
    }

    // 250ms デバウンス用 (打鍵停止後に Tier 2 英語プレビューを非同期取得)
    private var debounceWorkItem: DispatchWorkItem?
    private weak var lastClient: (any IMKTextInput)?

    // 文節 (単語) ごとの変換状態
    private struct ClauseItem {
        var kana: String
        var candidates: [String]
        var selectedIndex: Int
        var selectedText: String {
            guard !candidates.isEmpty else { return kana }
            return candidates[min(max(0, selectedIndex), candidates.count - 1)]
        }
    }
    private var clauses: [ClauseItem] = []
    private var activeClauseIndex: Int = 0
    private var clauseMode: Bool = false

    override func activateServer(_ sender: Any!) {
        super.activateServer(sender)
        updateCachedAppTag()
    }

    // メニューバーの入力ソースメニューからモード切替・辞書登録UIを開けるようにする
    override func menu() -> NSMenu! {
        let m = NSMenu(title: "IRUMIME")
        let modeLabel = manualModeOverride == nil ? "自動判定" : (manualModeOverride!.contains("CHAT") ? "通常(CHAT)固定" : "開発(DEV)固定")
        let statusItem = NSMenuItem(title: "IRUMIME v3.1 (\(modeLabel))", action: nil, keyEquivalent: "")
        statusItem.isEnabled = false
        m.addItem(statusItem)
        m.addItem(NSMenuItem.separator())

        let autoItem = NSMenuItem(title: "変換モード: 自動判定 (アプリ別)", action: #selector(setModeAuto(_:)), keyEquivalent: "")
        autoItem.target = self
        autoItem.state = (manualModeOverride == nil) ? .on : .off
        m.addItem(autoItem)

        let chatItem = NSMenuItem(title: "変換モード: 通常 (CHAT) に固定", action: #selector(setModeChat(_:)), keyEquivalent: "")
        chatItem.target = self
        chatItem.state = (manualModeOverride == "CHAT:MANUAL") ? .on : .off
        m.addItem(chatItem)

        let devItem = NSMenuItem(title: "変換モード: 開発 (DEV) に固定", action: #selector(setModeDev(_:)), keyEquivalent: "")
        devItem.target = self
        devItem.state = (manualModeOverride == "DEV:MANUAL") ? .on : .off
        m.addItem(devItem)

        m.addItem(NSMenuItem.separator())

        let regItem = NSMenuItem(title: "ユーザー辞書を登録 / 編集...", action: #selector(openUserDictUI(_:)), keyEquivalent: "")
        regItem.target = self
        m.addItem(regItem)

        let jsonItem = NSMenuItem(title: "ユーザー辞書 (JSON) を開く", action: #selector(openUserDictJSON(_:)), keyEquivalent: "")
        jsonItem.target = self
        m.addItem(jsonItem)
        return m
    }

    @objc func setModeAuto(_ sender: Any?) { manualModeOverride = nil }
    @objc func setModeChat(_ sender: Any?) { manualModeOverride = "CHAT:MANUAL" }
    @objc func setModeDev(_ sender: Any?) { manualModeOverride = "DEV:MANUAL" }

    @objc func openUserDictUI(_ sender: Any?) {
        OnishiUserDictWindowController.shared.show()
    }

    @objc func openUserDictJSON(_ sender: Any?) {
        NSWorkspace.shared.open(URL(fileURLWithPath: "__PROJECT_DIR__/data/dicts/user_dictionary.json"))
    }

    override func deactivateServer(_ sender: Any!) {
        cancelDebounce()
        OnishiCandidateWindow.shared.hide()
        super.deactivateServer(sender)
    }

    private func updateCachedAppTag() {
        guard let app = NSWorkspace.shared.frontmostApplication else {
            cachedAppTag = "CHAT:GENERAL"
            return
        }
        let bid = app.bundleIdentifier?.lowercased() ?? ""
        let name = app.localizedName?.lowercased() ?? ""
        let target = bid + " " + name

        let devKeywords = [
            // エディタ・IDE
            "vscode", "visual studio", "cursor", "antigravity", "windsurf", "zed", "xcode",
            "jetbrains", "intellij", "pycharm", "webstorm", "goland", "rustrover", "clion",
            "rider", "phpstorm", "rubymine", "datagrip", "androidstudio", "sublime", "nova",
            "bbedit", "coteditor", "neovim", "nvim", "vim", "emacs", "eclipse",
            // ターミナル
            "terminal", "iterm", "warp", "ghostty", "alacritty", "wezterm", "kitty",
            "hyper", "tabby", "rio", "waveterm",
            // 開発・API・DB・Gitツール
            "docker", "orbstack", "postman", "insomnia", "bruno", "tableplus", "dbeaver",
            "sequel", "fork", "sourcetree", "tower", "github"
        ]
        let mailKeywords = [
            "apple.mail", "outlook", "spark", "mimestream", "airmail", "thunderbird",
            "canary", "superhuman", "missive", "fastmail", "mail"
        ]
        let chatKeywords = [
            "slack", "discord", "teams", "line", "telegram", "whatsapp", "zoom",
            "notion", "obsidian", "craft", "bear", "notes", "chrome", "safari",
            "arc", "firefox", "brave", "edge", "vivaldi", "orion"
        ]

        if devKeywords.contains(where: { target.contains($0) }) {
            cachedAppTag = "DEV:IDE"
        } else if mailKeywords.contains(where: { target.contains($0) }) {
            cachedAppTag = "MAIL:CLIENT"
        } else if chatKeywords.contains(where: { target.contains($0) }) {
            cachedAppTag = "CHAT:APP"
        } else {
            cachedAppTag = "CHAT:GENERAL"
        }
    }

    private func cancelDebounce() {
        debounceWorkItem?.cancel()
        debounceWorkItem = nil
    }

    private func scheduleTier2PreviewDebounce(client: IMKTextInput) {
        cancelDebounce()
        guard !rawBuffer.isEmpty, !isCodeFirstAscii, rawBuffer.count >= 3 else { return }

        let snapshotRaw = rawBuffer
        let snapshotTag = effectiveAppTag
        let snapshotCtx = leftContext

        let work = DispatchWorkItem { [weak self] in
            DispatchQueue.global(qos: .userInitiated).async {
                guard let resp = queryOnishiDaemon(payload: [
                    "cmd": "PREVIEW",
                    "raw": snapshotRaw,
                    "app_tag": snapshotTag,
                    "left_context": snapshotCtx
                ]) else { return }

                let preview = (resp["tab_preview"] as? String) ?? ""
                DispatchQueue.main.async {
                    guard let self = self, self.rawBuffer == snapshotRaw, !preview.isEmpty else { return }
                    self.tabPreview = preview
                    self.refreshCandidateWindow(client: client)
                }
            }
        }
        debounceWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25, execute: work)
    }

    override func handle(_ event: NSEvent!, client sender: Any!) -> Bool {
        guard let event = event, event.type == .keyDown, let client = sender as? IMKTextInput else {
            return false
        }
        lastClient = client

        // Secure Input (パスワード入力欄) の場合はAI推論・ログを完全バイパス
        if IsSecureEventInputEnabled() {
            OnishiCandidateWindow.shared.hide()
            return false
        }

        let keyCode = event.keyCode
        let flags = event.modifierFlags.intersection(.deviceIndependentFlagsMask)
        let chars = event.characters ?? ""
        let isCtrl = flags.contains(.control)
        let isCmd = flags.contains(.command) || flags.contains(.option)

        if isCmd {
            if !rawBuffer.isEmpty { commitCurrent(client: client) }
            return false
        }

        // 1. Ctrl+J (ひらがな) / Ctrl+K (カタカナ) / Ctrl+B・Ctrl+F (文節・カーソル移動フォールバック)
        if isCtrl && !rawBuffer.isEmpty {
            let noCtrlChars = event.charactersIgnoringModifiers?.lowercased() ?? ""
            if noCtrlChars == "j" || noCtrlChars == "k" {
                cancelDebounce()
                let cmd = (noCtrlChars == "j") ? "CTRL_J" : "CTRL_K"
                if let resp = queryOnishiDaemon(payload: ["cmd": cmd, "raw": rawBuffer, "app_tag": effectiveAppTag]) {
                    currentPreview = (resp["text"] as? String) ?? currentPreview
                    candidates = (resp["candidates"] as? [String]) ?? [currentPreview]
                    candidateIndex = 0
                    cursorOffset = currentPreview.count
                    lastAction = cmd
                    updateMarkedText(client: client)
                    refreshCandidateWindow(client: client)
                }
                return true
            }
            if noCtrlChars == "b" {
                cursorOffset = max(0, cursorOffset - 1)
                updateMarkedText(client: client)
                return true
            }
            if noCtrlChars == "f" {
                cursorOffset = min(currentPreview.count, cursorOffset + 1)
                updateMarkedText(client: client)
                return true
            }
        }

        // 2. 矢印キー (↑/↓: 候補選択, ←/→: 文節/カーソル位置の微調整フォールバック)
        if !rawBuffer.isEmpty {
            let shiftHeld = event.modifierFlags.contains(.shift)
            if keyCode == 125 { // Down arrow
                if clauseMode && !clauses.isEmpty {
                    let cands = clauses[activeClauseIndex].candidates
                    if !cands.isEmpty {
                        clauses[activeClauseIndex].selectedIndex = (clauses[activeClauseIndex].selectedIndex + 1) % cands.count
                        syncFromClauses(client: client)
                    }
                } else if !candidates.isEmpty {
                    candidateIndex = (candidateIndex + 1) % candidates.count
                    currentPreview = candidates[candidateIndex]
                    cursorOffset = currentPreview.count
                    updateMarkedText(client: client)
                    refreshCandidateWindow(client: client)
                }
                return true
            }
            if keyCode == 126 { // Up arrow
                if clauseMode && !clauses.isEmpty {
                    let cands = clauses[activeClauseIndex].candidates
                    if !cands.isEmpty {
                        clauses[activeClauseIndex].selectedIndex = (clauses[activeClauseIndex].selectedIndex - 1 + cands.count) % cands.count
                        syncFromClauses(client: client)
                    }
                } else if !candidates.isEmpty {
                    candidateIndex = (candidateIndex - 1 + candidates.count) % candidates.count
                    currentPreview = candidates[candidateIndex]
                    cursorOffset = currentPreview.count
                    updateMarkedText(client: client)
                    refreshCandidateWindow(client: client)
                }
                return true
            }
            if keyCode == 123 { // Left arrow (Shift+←: 文節を縮める / ←: 前の文節へ)
                if shiftHeld {
                    if !clauseMode { enterClauseMode(client: client, startAtFirst: false) }
                    else { resizeActiveClause(delta: -1, client: client) }
                } else {
                    if !clauseMode {
                        enterClauseMode(client: client, startAtFirst: false)
                    } else {
                        activeClauseIndex = max(0, activeClauseIndex - 1)
                        syncFromClauses(client: client)
                    }
                }
                return true
            }
            if keyCode == 124 { // Right arrow (Shift+→: 文節を伸ばす / →: 次の文節へ)
                if shiftHeld {
                    if !clauseMode { enterClauseMode(client: client, startAtFirst: true) }
                    else { resizeActiveClause(delta: 1, client: client) }
                } else {
                    if !clauseMode {
                        enterClauseMode(client: client, startAtFirst: true)
                    } else {
                        activeClauseIndex = min(max(0, clauses.count - 1), activeClauseIndex + 1)
                        syncFromClauses(client: client)
                    }
                }
                return true
            }
        }

        // 3. Enter / Return (確定 + SQLiteログ送信)
        if keyCode == 36 || keyCode == 76 {
            if rawBuffer.isEmpty { return false }
            commitCurrent(client: client)
            return true
        }

        // 4. Escape (キャンセル)
        if keyCode == 53 {
            if rawBuffer.isEmpty { return false }
            cancelDebounce()
            rawBuffer = ""
            currentPreview = ""
            candidates = []
            clauses = []
            activeClauseIndex = 0
            clauseMode = false
            tabPreview = ""
            cursorOffset = 0
            OnishiCandidateWindow.shared.hide()
            client.setMarkedText("", selectionRange: NSRange(location: 0, length: 0), replacementRange: NSRange(location: NSNotFound, length: 0))
            return true
        }

        // 5. Backspace (表示中の1文字/1モーラ単位でスッキリ削除)
        if keyCode == 51 {
            if rawBuffer.isEmpty { return false }
            cancelDebounce()
            let vowels: Set<Character> = ["a", "i", "u", "e", "o", "A", "I", "U", "E", "O"]
            let lastCh = rawBuffer.removeLast()
            // 末尾が母音だった場合、直前の子音(最大2文字: sh, ch, ts, ky等)もまとめて1モーラ分消す
            if vowels.contains(lastCh) && !isCodeFirstAscii && !rawBuffer.isEmpty {
                if let prev1 = rawBuffer.last, prev1.isLetter && !vowels.contains(prev1) && prev1 != "n" && prev1 != "N" {
                    rawBuffer.removeLast()
                    if let prev2 = rawBuffer.last, prev2.isLetter && !vowels.contains(prev2) && prev2 == prev1 {
                        // 促音(っ)の1つ目は残す
                    } else if let prev2 = rawBuffer.last, ["s", "c", "t", "k", "h", "m", "r", "g", "z", "d", "b", "p", "n"].contains(prev2.lowercased()) {
                        let pair = String([prev2, prev1]).lowercased()
                        if ["sh", "ch", "ts", "ky", "sy", "ty", "ny", "hy", "my", "ry", "gy", "zy", "dy", "by", "py"].contains(pair) {
                            rawBuffer.removeLast()
                        }
                    }
                }
            }
            if rawBuffer.isEmpty {
                currentPreview = ""
                candidates = []
                clauses = []
                activeClauseIndex = 0
                clauseMode = false
                tabPreview = ""
                cursorOffset = 0
                OnishiCandidateWindow.shared.hide()
                client.setMarkedText("", selectionRange: NSRange(location: 0, length: 0), replacementRange: NSRange(location: NSNotFound, length: 0))
            } else {
                refreshLiveConversion(client: client)
            }
            return true
        }

        // 6. Tab キー (VS Code Code-First保護中はIDEへ100%スルーパス / 日本語バッファ時は英語軸変換！)
        if keyCode == 48 {
            if rawBuffer.isEmpty {
                return false
            }
            if isCodeFirstAscii && effectiveAppTag.contains("DEV") {
                commitCurrent(client: client)
                return false
            }
            cancelDebounce()
            if lastAction == "TAB_EN" && candidates.count > 1 {
                candidateIndex = (candidateIndex + 1) % candidates.count
                currentPreview = candidates[candidateIndex]
                cursorOffset = currentPreview.count
                updateMarkedText(client: client)
                refreshCandidateWindow(client: client)
                return true
            }
            if let resp = queryOnishiDaemon(payload: ["cmd": "TAB", "raw": rawBuffer, "jp_text": currentPreview, "app_tag": effectiveAppTag, "left_context": leftContext]) {
                candidates = (resp["candidates"] as? [String]) ?? []
                candidateIndex = 0
                currentPreview = (resp["text"] as? String) ?? currentPreview
                tabPreview = (resp["tab_preview"] as? String) ?? currentPreview
                cursorOffset = currentPreview.count
                lastAction = "TAB_EN"
                updateMarkedText(client: client)
                refreshCandidateWindow(client: client)
            }
            return true
        }

        // 7. Space キー (文節モード時は選択中の文節のみ候補送り / 長文で初回Space時は文節モードへ移行して全ひらがな化を防ぐ)
        if keyCode == 49 {
            if rawBuffer.isEmpty { return false }
            cancelDebounce()
            if clauseMode && !clauses.isEmpty {
                let cands = clauses[activeClauseIndex].candidates
                if cands.count > 1 {
                    clauses[activeClauseIndex].selectedIndex = (clauses[activeClauseIndex].selectedIndex + 1) % cands.count
                    syncFromClauses(client: client)
                }
                return true
            }
            if lastAction != "SPACE" && resolvedKana.count >= 8 {
                enterClauseMode(client: client, startAtFirst: true)
                if clauseMode {
                    return true
                }
            }
            if lastAction == "SPACE" && candidates.count > 1 {
                candidateIndex = (candidateIndex + 1) % candidates.count
                currentPreview = candidates[candidateIndex]
                cursorOffset = currentPreview.count
                updateMarkedText(client: client)
                refreshCandidateWindow(client: client)
                return true
            }
            if let resp = queryOnishiDaemon(payload: ["cmd": "SPACE", "raw": rawBuffer, "app_tag": effectiveAppTag, "left_context": leftContext]) {
                candidates = (resp["candidates"] as? [String]) ?? []
                candidateIndex = (candidates.count > 1) ? 1 : 0
                currentPreview = candidates.isEmpty ? currentPreview : candidates[candidateIndex]
                cursorOffset = currentPreview.count
                lastAction = "SPACE"
                updateMarkedText(client: client)
                refreshCandidateWindow(client: client)
            }
            return true
        }

        // 8. 数字は常に半角固定 (未確定バッファが空なら即座に半角確定、入力中ならそのままバッファへ)
        if chars.count == 1, let ch = chars.first, ch >= "0" && ch <= "9" {
            if rawBuffer.isEmpty {
                client.insertText(chars, replacementRange: NSRange(location: NSNotFound, length: 0))
                leftContext = String((leftContext + chars).suffix(40))
                return true
            }
            rawBuffer.append(chars)
            lastAction = "ENTER"
            refreshLiveConversion(client: client)
            return true
        }

        // 8b. 通常の印字可能文字 (アルファベット・アンダースコア・伸ばし棒)
        if let scalar = chars.unicodeScalars.first, chars.count == 1,
           (CharacterSet.alphanumerics.contains(scalar) || chars == "-" || chars == "_") {
            if chars == "-" && rawBuffer.isEmpty && !effectiveAppTag.contains("DEV") {
                client.insertText("ー", replacementRange: NSRange(location: NSNotFound, length: 0))
                leftContext = String((leftContext + "ー").suffix(40))
                return true
            }
            rawBuffer.append(chars)
            lastAction = "ENTER"
            refreshLiveConversion(client: client)
            return true
        }

        // 9. 日本語全角句読点・記号マッピング (入力中バッファにそのまま繋げて文全体の変換・Tab英訳を維持)
        let jpPunctMap: [String: String] = [
            "?": "？", "!": "！", ",": "、", ".": "。", "/": "・", "~": "〜", "[": "「", "]": "」", "(": "（", ")": "）"
        ]
        if let fullPunct = jpPunctMap[chars] {
            let shouldUseFullWidth = !effectiveAppTag.contains("DEV") || (!rawBuffer.isEmpty && !isCodeFirstAscii)
            if shouldUseFullWidth {
                if rawBuffer.isEmpty {
                    client.insertText(fullPunct, replacementRange: NSRange(location: NSNotFound, length: 0))
                    leftContext = String((leftContext + fullPunct).suffix(40))
                } else {
                    rawBuffer.append(fullPunct)
                    lastAction = "ENTER"
                    refreshLiveConversion(client: client)
                }
                return true
            }
        }

        // 句読点や記号が押されたら現在のバッファを確定してからその記号を通す
        if !rawBuffer.isEmpty {
            commitCurrent(client: client)
        }
        return false
    }

    private func refreshLiveConversion(client: IMKTextInput) {
        clauses = []
        activeClauseIndex = 0
        clauseMode = false
        if let resp = queryOnishiDaemon(payload: [
            "cmd": "CONVERT",
            "raw": rawBuffer,
            "app_tag": effectiveAppTag,
            "left_context": leftContext
        ]) {
            currentPreview = (resp["text"] as? String) ?? rawBuffer
            aiTop1 = currentPreview
            resolvedKana = (resp["resolved_kana"] as? String) ?? rawBuffer
            isCodeFirstAscii = (resp["is_code_first"] as? Bool) ?? false
            candidates = (resp["candidates"] as? [String]) ?? [currentPreview]
            tabPreview = (resp["tab_preview"] as? String) ?? ""
            candidateIndex = 0
            cursorOffset = currentPreview.count
        } else {
            currentPreview = rawBuffer
            candidates = [rawBuffer]
            tabPreview = ""
            cursorOffset = currentPreview.count
        }
        updateMarkedText(client: client)
        refreshCandidateWindow(client: client)
        scheduleTier2PreviewDebounce(client: client)
    }

    private func refreshCandidateWindow(client: IMKTextInput) {
        var rect = NSRect.zero
        _ = client.attributes(forCharacterIndex: 0, lineHeightRectangle: &rect)
        if rect.origin.x <= 2 && rect.origin.y <= 2 {
            var actualRange = NSRange(location: 0, length: 0)
            rect = client.firstRect(forCharacterRange: NSRange(location: 0, length: 0), actualRange: &actualRange)
        }
        let tagSuffix = (manualModeOverride == nil) ? "自動" : "固定"
        let displayTag = (effectiveAppTag.components(separatedBy: ":").first ?? "AI") + "·" + tagSuffix
        OnishiCandidateWindow.shared.update(
            candidates: candidates,
            selectedIndex: candidateIndex,
            tabPreview: tabPreview,
            appTag: displayTag,
            cursorRect: rect
        )
    }

    private func fetchClauseCandidates(kana: String) -> [String] {
        if let resp = queryOnishiDaemon(payload: [
            "cmd": "CLAUSE_CANDS",
            "kana": kana,
            "app_tag": effectiveAppTag
        ]), let cands = resp["candidates"] as? [String], !cands.isEmpty {
            return cands
        }
        return [kana]
    }

    private func enterClauseMode(client: IMKTextInput, startAtFirst: Bool) {
        cancelDebounce()
        let prevPreview = currentPreview
        guard let resp = queryOnishiDaemon(payload: [
            "cmd": "CLAUSES",
            "raw": rawBuffer,
            "app_tag": effectiveAppTag
        ]), let rawClauses = resp["clauses"] as? [[String: Any]], !rawClauses.isEmpty else {
            return
        }
        var remaining = prevPreview
        clauses = rawClauses.map { item in
            let kana = (item["kana"] as? String) ?? ""
            let rawCands = (item["candidates"] as? [String]) ?? [kana]
            let cands = rawCands.isEmpty ? [kana] : rawCands
            var bestIdx = 0
            var bestLen = -1
            for (idx, cand) in cands.enumerated() {
                if !cand.isEmpty && remaining.hasPrefix(cand) && cand.count > bestLen {
                    bestLen = cand.count
                    bestIdx = idx
                }
            }
            if bestLen > 0 {
                remaining = String(remaining.dropFirst(bestLen))
            }
            return ClauseItem(kana: kana, candidates: cands, selectedIndex: bestIdx)
        }
        clauseMode = true
        activeClauseIndex = startAtFirst ? 0 : max(0, clauses.count - 1)
        syncFromClauses(client: client)
    }

    private func resizeActiveClause(delta: Int, client: IMKTextInput) {
        guard clauseMode, activeClauseIndex < clauses.count else { return }
        if delta < 0 {
            guard clauses[activeClauseIndex].kana.count > 1 else { return }
            let moved = String(clauses[activeClauseIndex].kana.removeLast())
            clauses[activeClauseIndex].candidates = fetchClauseCandidates(kana: clauses[activeClauseIndex].kana)
            clauses[activeClauseIndex].selectedIndex = 0
            if activeClauseIndex + 1 < clauses.count {
                clauses[activeClauseIndex + 1].kana = moved + clauses[activeClauseIndex + 1].kana
                clauses[activeClauseIndex + 1].candidates = fetchClauseCandidates(kana: clauses[activeClauseIndex + 1].kana)
                clauses[activeClauseIndex + 1].selectedIndex = 0
            } else {
                clauses.insert(ClauseItem(kana: moved, candidates: fetchClauseCandidates(kana: moved), selectedIndex: 0), at: activeClauseIndex + 1)
            }
        } else if delta > 0 {
            guard activeClauseIndex + 1 < clauses.count, !clauses[activeClauseIndex + 1].kana.isEmpty else { return }
            let moved = String(clauses[activeClauseIndex + 1].kana.removeFirst())
            clauses[activeClauseIndex].kana.append(moved)
            clauses[activeClauseIndex].candidates = fetchClauseCandidates(kana: clauses[activeClauseIndex].kana)
            clauses[activeClauseIndex].selectedIndex = 0
            if clauses[activeClauseIndex + 1].kana.isEmpty {
                clauses.remove(at: activeClauseIndex + 1)
            } else {
                clauses[activeClauseIndex + 1].candidates = fetchClauseCandidates(kana: clauses[activeClauseIndex + 1].kana)
                clauses[activeClauseIndex + 1].selectedIndex = 0
            }
        }
        syncFromClauses(client: client)
    }

    private func syncFromClauses(client: IMKTextInput) {
        guard clauseMode, !clauses.isEmpty else { return }
        activeClauseIndex = max(0, min(activeClauseIndex, clauses.count - 1))
        currentPreview = clauses.map { $0.selectedText }.joined()
        let active = clauses[activeClauseIndex]
        candidates = active.candidates
        candidateIndex = active.selectedIndex
        lastAction = "CLAUSE"
        var offset = 0
        for i in 0...activeClauseIndex {
            offset += clauses[i].selectedText.count
        }
        cursorOffset = offset
        updateMarkedText(client: client)
        refreshCandidateWindow(client: client)
    }

    private func updateMarkedText(client: IMKTextInput) {
        let attrStr: NSAttributedString
        if clauseMode && !clauses.isEmpty {
            let mutable = NSMutableAttributedString()
            for (idx, clause) in clauses.enumerated() {
                let isActive = (idx == activeClauseIndex)
                var attrs: [NSAttributedString.Key: Any] = [
                    .underlineStyle: isActive ? NSUnderlineStyle.thick.rawValue : NSUnderlineStyle.single.rawValue,
                    .underlineColor: isActive ? NSColor.systemCyan : NSColor.tertiaryLabelColor
                ]
                if isActive {
                    attrs[.backgroundColor] = NSColor.systemCyan.withAlphaComponent(0.18)
                }
                mutable.append(NSAttributedString(string: clause.selectedText, attributes: attrs))
            }
            attrStr = mutable
        } else {
            attrStr = NSAttributedString(string: currentPreview)
        }
        let safeLoc = max(0, min(cursorOffset, currentPreview.count))
        client.setMarkedText(
            attrStr,
            selectionRange: NSRange(location: safeLoc, length: 0),
            replacementRange: NSRange(location: NSNotFound, length: 0)
        )
    }

    private func commitCurrent(client: IMKTextInput) {
        cancelDebounce()
        OnishiCandidateWindow.shared.hide()
        let finalStr = currentPreview.isEmpty ? rawBuffer : currentPreview
        client.insertText(finalStr, replacementRange: NSRange(location: NSNotFound, length: 0))
        let payload: [String: Any] = [
            "cmd": "COMMIT",
            "raw": rawBuffer,
            "resolved_kana": resolvedKana,
            "ai_top1": aiTop1,
            "user_final": finalStr,
            "action": lastAction,
            "app_tag": effectiveAppTag,
            "left_context": leftContext
        ]
        DispatchQueue.global(qos: .utility).async {
            _ = queryOnishiDaemon(payload: payload)
        }
        leftContext = String((leftContext + finalStr).suffix(40))
        rawBuffer = ""
        currentPreview = ""
        isCodeFirstAscii = false
        candidates = []
        clauses = []
        activeClauseIndex = 0
        clauseMode = false
        tabPreview = ""
        cursorOffset = 0
    }
}

let kConnectionName = "com.irumi.inputmethod.IRUMIME_Connection"
let bundleID = Bundle.main.bundleIdentifier ?? "com.irumi.inputmethod.IRUMIME"
guard let server = IMKServer(name: kConnectionName, bundleIdentifier: bundleID) else {
    fatalError("Failed to initialize IMKServer")
}
NSApplication.shared.run()
SWIFT

sed -i '' "s|__PROJECT_DIR__|${PROJECT_DIR}|g" "build/main.swift"

echo "🔨 Swiftコンパイラ (swiftc) で IRUMIME.app (v3.1) をネイティブビルド中..."
swiftc "build/main.swift" \
    -o "${BUILD_DIR}/MacOS/${APP_NAME}" \
    -framework Cocoa \
    -framework InputMethodKit \
    -framework Carbon \
    -O

# アドホック署名 (macOS Apple Silicon での実行に必須)
codesign --force --deep --sign - "build/${APP_NAME}.app"
echo "✅ ビルド＆署名完了: build/${APP_NAME}.app"

# ~/Library/Input Methods/ へ自動インストール (旧OnishiAIIME.appを削除し、LaunchServices再登録)
mkdir -p "${HOME}/Library/Input Methods"
rm -rf "${HOME}/Library/Input Methods/OnishiAIIME.app" "${INSTALL_DIR}"
cp -R "build/${APP_NAME}.app" "${INSTALL_DIR}"
codesign --force --deep --sign - "${INSTALL_DIR}"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "${INSTALL_DIR}" || true
echo "🎉 インストール完了: ${INSTALL_DIR}"
echo "   ※システム設定 > キーボード > 入力ソース から「IRUMIME」を追加して利用できます。"
