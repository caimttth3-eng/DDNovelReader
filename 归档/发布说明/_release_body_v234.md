# 多多朗读 v2.3.4

这一版解决「每次重开软件、点开桌面模式都要重新拉窗口」的问题：打开**记住窗口**后，主窗口和桌面模式各记各的尺寸和位置；窗口被拖到找不回来的地方时，右键托盘图标点一下就回原位。

## 更新说明

- 设置里新增「记住窗口」：打开后主窗口和桌面模式各记各的尺寸和位置，下次打开直接回到原样，不用再调；默认关闭。
- 窗口被拖到不好找的位置时，右键托盘图标点「恢复默认位置」，主窗口和桌面模式一起回原位。

## 几点说明

- **默认关闭**：想让它记住，去设置里把「记住窗口」点成「开」；之后退出前是什么样，下次打开就是什么样。
- **最大化也会记住**：上次关软件时是最大化，下次打开还是最大化；还原窗口时的尺寸不会被最大化状态盖掉。
- **桌面模式的尺寸和位置真的会存住**：以前电脑上存的和实际用的不是同一份设置，位置一直没落地；这一版改成直接写进设置文件。
- **老数据不用迁移**：书架、进度、书签、语音缓存、阅读统计都接着用，覆盖升级即可。

## 升级提示

- 直接覆盖旧版本即可，不需要重装或清缓存。
- 打开「记住窗口」后，拉一次大小、挪一次位置，下次就记住了。

## 下载与安装

**Windows（单文件版）**：`DDNovelReader_v2.3.4_Windows.exe`

1. 下载后双击就能用（不用安装，第一次打开会稍微慢一点）
2. 如果系统提示「Windows 已保护你的电脑」，点「更多信息」→「仍要运行」

**Windows（解压版，电脑比较旧或硬盘是机械盘时推荐）**：`DDNovelReader_v2.3.4_Windows_onedir.zip`

1. 解压得到一个 `多多朗读` 文件夹
2. 进去双击 `多多朗读.exe`（打开快，不用每次解压）

**macOS**：`DDNovelReader-macOS_v2.3.4.dmg`（推荐）或 `DDNovelReader-macOS_v2.3.4.zip`

1. **DMG**：双击打开 → 把 `DDNovelReader.app` 拖到「应用程序」文件夹
2. **ZIP**：双击解压出 `DDNovelReader.app`，拖到「应用程序」文件夹
3. 第一次打开如果说「无法验证开发者」：右键 app → 打开 → 再点一次「打开」
4. 如果说「已损坏，无法打开」：打开终端执行 `sudo xattr -dr com.apple.quarantine /Applications/DDNovelReader.app` 再试

**Linux**：`DDNovelReader_v2.3.4_Linux.zip`

1. 解压后在终端进入文件所在文件夹
2. 给执行权限：`chmod +x DDNovelReader`
3. 运行：`./DDNovelReader`
4. 想用本机语音朗读要先装 espeak：Ubuntu/Debian 执行 `sudo apt install espeak`，Fedora 执行 `sudo dnf install espeak-ng`（用在线语音不用装）

**Android / iOS**：桌面版这一版只动窗口，移动端仍是原版本；手机端装包见移动版 Releases 的 APK / 未签名 IPA（iOS 需 Sideloadly 等工具自签，免费签名 7 天到期后覆盖重签）。

## 数据存放位置

- **Windows**：`%APPDATA%\DDNovelReader\`
- **macOS / Linux**：`~/DDNovelReader/`

里面有什么：

- `library.json` — 书架、读到第几页、所有设置（窗口尺寸和位置也在这里）
- `cache/` — 书的解析缓存（可以在「缓存管理」里改到别的盘）
- `cache/art/` — 书里的插图（跟着缓存目录走，清缓存时会一起清）
- `cache/sources/` — 自动备份的原书文件
- `cache/lan/` — 局域网同步用的文件（同步记录 + 手机传过来的书）
- `tts_cache/` — 整本语音缓存（可以改到别的盘）
- `stats.json` — 阅读统计
