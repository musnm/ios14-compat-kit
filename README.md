# ios14-compat-kit

把任意 iOS 15/16/17 时代的 SwiftUI 工程降到 **iOS 14.0** 部署目标的可复用工具包。

零宿主依赖：`shims/` 里所有代码只用系统框架，不引用任何应用内部符号。
可以直接拷进任何 Xcode 工程。

---

## 这个包能做什么、不能做什么

### 能做

- **垫片（shims）**：iOS 15/16 改名或新增的 SwiftUI/UIKit API → 调用形状不变的替代实现
- **审计（audit）**：扫描任意 Swift 树，列出所有 iOS 15+ API 调用点，按 iOS 版本分类
- **迁移（migrate）**：基于**括号配对**改写调用点，不是行式正则（行式正则会毁掉跨行参数和字符串插值）
- **SPM 供应商化（vendor）**：把声明 `.iOS(.v15)` 的包内联成本地副本

### 不能做

这三条是硬限制，遇到就必须换方案：

| 卡点 | 为什么垫不了 |
|---|---|
| **SwiftData** | iOS 17 才有，没有任何可用的低版本对应物。整个持久层要换回 Core Data |
| **Observation（`@Observable`）** | iOS 17 才有，只能退回 `ObservableObject` + `@Published`，是全树重写而非改名 |
| **`NavigationStack` 深层语义** | `path` 绑定 / 类型擦除 / 状态恢复。`CompatNavigation` 只做改名，遇到深层特性会行为错乱 |

另外，`onChange(of:initial:)`、`.scrollPosition`、`@Entry` 宏等 iOS 17+ 特性也不在覆盖范围。

**先跑 `audit`**：如果报告里 `SwiftData` / `Observable` / `NavigationStack` 命中数不是 0，先评估是否值得继续。

---

## 目录结构

```
shims/
├── Compat/            # iOS 15/16 改名或新增的 SwiftUI/UIKit API
│   ├── CompatPhotoPicker.swift        PhotosPicker → PHPickerViewController
│   ├── CompatToolbar.swift            toolbar(_:for:) 及 topBar 位置
│   ├── CompatNavigation.swift         NavigationStack 调用改名为 NavigationView 风格
│   ├── CompatLabeledContent.swift     LabeledContent
│   ├── CompatShareLink.swift          ShareLink
│   ├── CompatFlowLayout.swift         Layout 协议 → 手写 flow
│   ├── CompatGeometry.swift           尺寸/全局 frame/顶部安全区发布
│   ├── CompatPresentation.swift       presentationDetents 等
│   └── CompatShapes.swift             iOS 16 新增 Shape
└── Compat14/          # 14 上无运行时对应物的值类型与行为
    ├── Compat14Core.swift             URLSession async、Task.sleep(for:)、Date 格式化
    ├── Compat14UI.swift               Font.monospaced、focus 桥、文本选择 no-op
    └── Compat14Views.swift            alert/sheet 桥、拖放

tools/
├── ios14_audit.py          扫描 iOS 15+ API 调用点，出报告
├── ios14_migrate.py        分步迁移驱动（步骤幂等）
├── ios16_migrate.py        iOS 16 专项迁移
├── ios14_extra_migrate.py  补充迁移步骤
├── ios14_fix_attributed.py AttributedString 专项
├── ios14_fix_manual.py     需人工判断的残留
├── ios14_vendor_spm.sh     SPM 包供应商化
├── scan_strings.py         扫待本地化字符串
└── localize_swift.py       Swift 内联字符串抽取
```

---

## 快速开始

### 0. 备份

```sh
git init && git add -A && git commit -m "before ios14 downgrade"
git checkout -b ios14-compat
```

### 1. 审计

```sh
python3 tools/ios14_audit.py /path/to/your/project
```

输出按 iOS 版本分组的命中表。**先看这张表再决定要不要继续。**

```sh
# 或走环境变量
COMPAT_ROOT=/path/to/project python3 tools/ios14_audit.py
```

### 2. 降部署目标

```sh
# 找出工程里所有部署目标
grep -rn 'IPHONEOS_DEPLOYMENT_TARGET' *.xcodeproj/project.pbxproj | sort -u
```

全部改成 `14.0`。**每个 configuration 都要改**，漏一个就会在链接期报诡异的 min-version 错。
若有 SPM 包，还要处理它们的 `Package.swift` 平台声明（见第 4 步）。

### 3. 引入垫片

```sh
cp -R shims/Compat shims/Compat14 /path/to/project/YourApp/Shared/
```

在 Xcode 里把这两个目录加进 app target（**不要**加进测试 target）。
注意 `Compat14/` 必须在 `Compat/` 之后编译，或者干脆合并成一个 target。

### 4. SPM 包供应商化

```sh
./tools/ios14_vendor_spm.sh                       # clone 固定 tag 到 deps/spm/
./tools/ios14_vendor_spm.sh --from /path/to/cache # 离线：从现有 checkout 复制
```

每个 vendored 树会带一个 `VENDORED_FROM.txt` 记录 upstream URL / tag / commit。

**`.iOS(.v15)` 的包必须 vendor**：SwiftPM 在 14.0 部署目标下会直接拒绝解析。
更麻烦的是带**预编译二进制 target** 的包——它们的 `MinimumOSVersion` 写在 xcframework 里，
改 `Package.swift` 也没用，iOS 14 的 dyld 会拒绝加载。这种包只能要么重新编译、要么编译时用
`#if` 整段摘掉。

### 5. 逐步迁移

```sh
# 每步先 --check 再 --apply，一步一提交
python3 tools/ios14_migrate.py --list
python3 tools/ios14_migrate.py --step <name> --check
python3 tools/ios14_migrate.py --step <name> --apply
```

步骤幂等：同一步跑两次，第二次不改任何东西。

**关键设计**：改写工作在**平衡括号**上，不在行上。`.foregroundStyle(...)` 的参数经常跨多行、
含嵌套调用和三元表达式，行式正则会把它们切碎，并且**静默破坏字符串插值**。
`ios14_migrate.py` 里的 `match_close()` 是带字符串状态机的括号配对扫描器。

### 6. 手工收尾

```sh
python3 tools/ios14_fix_manual.py --root /path/to/project
```

有些改动脚本没法安全表达（类型签名变化、协议一致性缺失），会列成清单交给人。

---

## 垫片覆盖面

### Compat14Core — 值类型与异步

| iOS 15/16 API | 替代 |
|---|---|
| `URLSession.data(for:)` | `compat14Data(for:)` |
| `URLSession.data(from:)` | `compat14Data(from:)` |
| `URLSession.bytes(for:)` | `compat14Bytes(for:)` |
| `URLSession.download(for:)` | `compat14Download(for:)` |
| `Task.sleep(for:)` | `compat14Sleep(for:)` |
| `Date.formatted(...)` | `compat14Formatted(...)` |

`URLSession` async 系列**正确传播取消**：取消外层 `Task` 会取消底层 `URLSessionTask`，
与 iOS 15 实现的行为一致。实现用 `withTaskCancellationHandler` + 一个加了锁的 `Compat14TaskBox`
把 task 从 closure 传给 `onCancel`。

### Compat14UI — 字体与焦点

| iOS 16 API | 替代 |
|---|---|
| `Font.monospaced()` | `Font.compat14Monospaced(_:)` |
| `@FocusState` | `Compat14FocusState` 桥 |
| `.textSelection(...)` | no-op |
| `.fontWeight(...)` | 映射到 `Font.Weight` |

### Compat — SwiftUI 视图 API

| iOS 16 | compat |
|---|---|
| `PhotosPickerItem` | `CompatPhotoItem` |
| `.photosPicker(isPresented:selection:maxSelectionCount:matching:)` | `.compatPhotoPicker(..., photoLibrary:)` |
| `item.loadTransferable(type: Data.self)` | `await item.loadData()` → `Data?` |
| `item.loadTransferable(type: VideoFileTransferable.self)` | `await item.loadFileURL()` → `URL?` |
| `.toolbar(_:for:)` | `.compatToolbar(_:for:)` |
| `.toolbarBackground(_:for:)` | `.compatToolbarBackground(_:for:)` |
| `.toolbarBackgroundVisibility(_:for:)` | `.compatToolbarBackgroundVisibility(_:for:)` |
| `.topBarTrailing` / `.topBarLeading` | `.compatTopBarTrailing` / `.compatTopBarLeading` |
| `LabeledContent` | `CompatLabeledContent` |
| `ShareLink` | `CompatShareLink` |

`CompatPhotoPicker` 的两个细节值得注意：

- `loadData()` 走 `loadDataRepresentation`，**保留原始编码字节**（PNG/HEIC/GIF，EXIF 完整），
  不重新编码
- `loadFileURL()` 必须把文件**拷出** provider 的临时目录——handler 返回后 provider 立刻删除

---

## 设计约定

写 `shims/` 里的代码时遵守：

1. **只用 iOS 13/14 API**。垫片内部不得依赖被垫的东西
2. **绝不标 `@available(iOS 15+)`**。这些符号在 14 上必须真实存在
3. **不遮蔽 SDK 名**。不要写 `struct AttributedString`，一律加 `Compat14` / `compat14` 前缀
4. **`@available` 阶梯放在垫片里**，不要散落到调用点

第 3 条尤其重要：遮蔽 SDK 类型名会在 future SDK 上造成歧义，编译期报错位置离现场很远。

---

## 验证清单

降级完成后逐条过：

- [ ] `xcodebuild -sdk iphoneos -configuration Release` 通过，**零 `@available` 警告**
- [ ] `grep -rn '@available(iOS 1[5-9]' --include=*.swift` 只在 `shims/` 之外为空
- [ ] 真机 iOS 14 跑起来（模拟器不够——很多 API 差异只在设备上暴露）
- [ ] 照片选择、工具条、字体、报警弹窗、分享、下拉刷新逐个手测
- [ ] `plutil -p YourApp.app/Info.plist | grep MinimumOSVersion` 确认是 14.0
- [ ] 所有嵌入 framework 的 `MinimumOSVersion` 都 ≤ 14.0（`otool -l` 检查）

最后一条最容易漏：**嵌入的 xcframework 二进制自带 `MinimumOSVersion`，
即使你的工程设成 14.0，dyld 也会拒绝加载**。

---

## 已知坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `configure: Permission denied` | CI 缓存恢复把脚本模式变回 0644 | `find . -name configure -exec chmod +x {} +` |
| 链接期 min-version 错 | 某个 configuration 的部署目标没改 | 全工程 `grep` 一遍 |
| dyld 拒绝加载嵌入框架 | 框架自身 `MinimumOSVersion` > 14.0 | 重新编译该框架，或 `#if` 摘掉 |
| SwiftPM 拒绝解析包 | 包的 `Package.swift` 声明 `.iOS(.v15)` | 走 `ios14_vendor_spm.sh` |
| type-check 超时 | 复杂 SwiftUI body 撞 10 秒上限 | 拆 body 成小方法，逐层收敛类型 |

最后一条在降级过程中会**变多**：类型推断在低版本 SDK 上更弱，原本能过的 body 可能超时。
`ios14_migrate.py` 不处理这个，需要人工拆。

---

## 来源与许可

本包的垫片实现与迁移方法提炼自
[`3173270152/minis-ci-build`](https://github.com/3173270152/minis-ci-build) 仓库中
`feature.patch` 的 iOS 14 兼容层部分（原工程 `OpenMinis/OpenMinis` 1.15）。

提取时已剥离全部宿主专有符号（原包里 `IntentResponseText.swift` 依赖应用内部
`AIChatViewModel`，`Compat14VAD.swift` 是应用语音链路的 stub，两者均已排除）。

**未包含**：原仓库的 `husk-jit.js` 及其 JIT 引导流程——该文件原样来自 Husk，
**GPL-2.0-or-later**，与本包的 MIT 不兼容。若你需要 iSH 的 JIT 外部区方案，
请直接从上游获取并自行处理许可。

本包以 MIT 发布。
