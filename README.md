# ios14-compat-kit

把任意 iOS 15/16/17 时代的 SwiftUI 工程降到 **iOS 14.0** 部署目标的可复用工具包。

**零宿主依赖**：`shims/` 里所有代码只用系统框架，不引用任何应用内部符号。
CI 有一条断言专门守着这一点（`grep` 宿主符号，命中即失败）。可以直接拷进任何 Xcode 工程。

---

## 先读这个：能做什么，不能做什么

### 能做

| 能力 | 入口 |
|---|---|
| 扫描任意 Swift 树，列出所有 iOS 15+ API 调用点，按版本分组 | `tools/ios14_audit.py` |
| iOS 15 API → 兼容符号的**分步**改写（28 个步骤，幂等） | `tools/ios14_migrate.py` |
| iOS 16 API → shim 的改写（11 个步骤） | `tools/ios16_migrate.py` |
| 格式化/滚动类零散 API 的收尾 | `tools/ios14_extra_migrate.py` |
| 声明 `.iOS(.v15)` 的 SPM 包本地化 | `tools/ios14_vendor_spm.sh` |
| 本地化键的抽取与改写 | `tools/scan_strings.py`、`tools/localize_swift.py` |
| `AttributedString` 站点的可移植性报告 | `tools/ios14_fix_attributed.py` |

### 不能做（三条硬限制）

| 卡点 | 为什么 | 该怎么办 |
|---|---|---|
| **SwiftData**（`@Model`、`import SwiftData`） | iOS 17 才有，**没有任何**低版本对应物 | 持久层换回 Core Data。这是重写，不是移植 |
| **Observation**（`@Observable`） | iOS 17 才有 | 退回 `ObservableObject` + `@Published`，**每个 model 类型都要改** |
| **`NavigationStack(path:)` 深层语义** | 路径绑定 / 类型擦除 / 状态恢复 | `Compat14PathStack` 保留 path 作为真相源，用一条隐藏的 `NavigationLink(isActive:)` 驱动；但依赖栈内部行为的代码仍要逐处看 |

**动手前先跑 `audit`。** 如果 iOS 17 那一栏不是 0，本工具包解决不了你的问题——先评估，别等第 1500 个编译错误才发现。

---

## 目录结构

```
shims/
├── Compat/                     # iOS 15/16 改名或新增的 SwiftUI/UIKit API（9 文件）
│   ├── CompatPhotoPicker.swift       PhotosPicker → PHPickerViewController
│   ├── CompatToolbar.swift           toolbar(_:for:) / toolbarBackground / placements
│   ├── CompatNavigation.swift        NavigationStack 包装 + 值驱动 NavigationLink
│   ├── CompatLabeledContent.swift    LabeledContent
│   ├── CompatShareLink.swift         ShareLink → UIActivityViewController
│   ├── CompatPresentation.swift      presentationDetents / drag indicator
│   ├── CompatFlowLayout.swift        Layout 协议 → 横向滚动回退
│   ├── CompatGeometry.swift          onGeometryChange（iOS 18）→ PreferenceKey
│   └── CompatShapes.swift            AnyShape / UnevenRoundedRectangle
└── Compat14/                   # 14 上无运行时对应物的值类型与行为（3 文件）
    ├── Compat14Core.swift            URLSession async/流式、sleep、Date、FocusState、
    │                                 LocalizationValue、WKWebView async JS、Locale、
    │                                 Notification、key window、Decimal、AVAsset、Publisher
    ├── Compat14UI.swift              视图修饰符：buttonStyle、safeAreaInset、refreshable、
    │                                 task、TimelineView、AsyncImage、swipeActions、
    │                                 alert、searchable、Material 背景、UIHostingConfiguration
    └── Compat14Views.swift           controlSize、overlay/background 对齐、AVFoundation
                                      异步加载、drop target、系统色

tools/                          # 10 个脚本，全部可用 COMPAT_ROOT 指向任意工程
docs/METHOD.md                  # 降级方法论：顺序、陷阱、为什么这样排序
examples/walkthrough.md         # 逐步演练（含 fixture）
```

---

## 快速开始

```sh
# 0. 备份
git init && git add -A && git commit -m "before ios14 downgrade"
git checkout -b ios14-compat

# 1. 审计（只读，几秒）
python3 tools/ios14_audit.py /path/to/project

# 2. 降部署目标（每个 configuration 都要改）
grep -rn 'IPHONEOS_DEPLOYMENT_TARGET' *.xcodeproj/project.pbxproj | sort -u

# 3. 引入垫片
cp -R shims/Compat shims/Compat14 /path/to/project/YourApp/Shared/

# 4. SPM 供应商化
./tools/ios14_vendor_spm.sh

# 5. 分步迁移（每一步单独提交）
python3 tools/ios14_migrate.py --list
python3 tools/ios14_migrate.py --step fs1 --check
python3 tools/ios14_migrate.py --step fs1 --apply
git commit -m "ios14: fs1"
```

### 参数化

所有脚本都认 `COMPAT_ROOT`：

```sh
COMPAT_ROOT=/path/to/project python3 tools/ios14_audit.py
python3 tools/ios14_migrate.py --root /path/to/project --step fs1
```

---

## 设计要点

### 为什么不用 sed

```swift
.foregroundStyle(
    isError ? Color.red : .secondary
)
```

参数跨行、含嵌套调用和三元。行式正则会把它切碎，而且会**静默破坏字符串插值**。
`ios14_migrate.py` 里的 `match_close()` 是带字符串状态机的括号配对扫描器，所有变换都在**完整平衡跨度**上做。

### fs1 / fs2 / fs3 为什么分开

按「能变成什么」分类，不按位置：

| 批次 | 内容 | 处理 |
|---|---|---|
| `fs1` | 纯/层级点色（`.secondary`、`.red`） | → `.foregroundColor(.red)` |
| `fs2` | 具体 `Color` 表达式 | → `.foregroundColor(someColor)` |
| `fs3` | 渐变、材质 | **只报告，不改写** |

`fs3` 是机械工具会静默产出错误像素的地方。渐变前景无法用 `.foregroundColor` 表达，
忠实写法是 `.foregroundColor(base).overlay(gradient.mask(glyph))`——这是逐站点的决定。

### 幂等

同一步跑两次，第二次零改动。这也是 CI 的断言之一。
`tools/ios14_fix_manual.py` 用另一种方式保证安全：每个替换断言 `old` 在文件里**恰好出现一次**，
0 次（已应用/代码移动）和 2 次以上（目标歧义）都跳过，绝不猜。

### 大文件的两段式写入

`shims/Compat14/Compat14UI.swift` 约 1983 行 / 68 KB。单个 contents-API 写入这个体积不可靠，
所以仓库里它由两段拼接：A 段到 `// MARK: - .searchable` 之前，B 段从该 MARK 到文件末尾。

```sh
python3 tools/assemble_ui.py --check          # 只核查
python3 tools/assemble_ui.py --apply          # 拼合并写回
```

`assemble_ui.py` 带一个字符串感知的括号平衡检查器（跳过注释和字符串字面量），
拼不出来或括号不平就拒绝写入。如果你只拿到 A 段，`--check` 会明确告出来。

---

## 验证清单

- [ ] Release 构建通过，`shims/` 之外零 `@available` 警告
- [ ] `plutil -p YourApp.app/Info.plist | grep MinimumOSVersion` → 14.0
- [ ] **每个嵌入 framework 的 `MinimumOSVersion` ≤ 14.0**（`otool -l` / `plutil -p`）
- [ ] 真机 iOS 14 跑起来（模拟器不够）
- [ ] 照片选择、工具条、字体、弹窗、分享、下拉刷新逐个手测
- [ ] 主输入框的键盘焦点
- [ ] 一次完整 push + 侧滑返回

最后一条嵌入框架的坑最容易漏：**xcframework 二进制自带 `MinimumOSVersion`，
即使工程设成 14.0，dyld 也会拒绝加载。**

完整方法论见 [`docs/METHOD.md`](docs/METHOD.md)。

---

## 已知坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `configure: Permission denied` | CI 缓存恢复把脚本模式变回 0644 | `find . -name configure -exec chmod +x {} +` |
| 链接期 min-version 错 | 某个 configuration 没改部署目标 | 全工程 `grep` 一遍 |
| dyld 拒绝加载嵌入框架 | 框架自身 `MinimumOSVersion` > 14.0 | 重新编译，或 `#if` 摘掉 + stub |
| SwiftPM 拒绝解析 | 包的 `Package.swift` 声明 `.iOS(.v15)` | `tools/ios14_vendor_spm.sh` |
| type-check 超时 | 复杂 SwiftUI body 撞 10 秒上限 | 拆 body。低版本 SDK 类型推断更弱，**降级过程中这条会变多** |

---

## 来源与许可

垫片实现与迁移方法提炼自
[`3173270152/minis-ci-build`](https://github.com/3173270152/minis-ci-build) 仓库中
`feature.patch` 的 iOS 14 兼容层部分（原工程 `OpenMinis/OpenMinis` 1.15）。

提取时已剥离全部宿主专有符号：

- 原包的 `IntentResponseText.swift` 依赖应用内部 `AIChatViewModel` —— 已排除
- 原包的 `Compat14VAD.swift` 是应用语音链路的 stub —— 已排除
- 原包的 `ios14_fix_manual.py` 是逐文件硬编码的宿主用例表 —— 已重写为模板
- 原包的 `brand_rename.py`（112 处宿主引用）、`fill_catalog.py`（14 处）—— 已排除

**明确未包含**：原仓库的 `husk-jit.js` 及其 JIT 引导流程。该文件原样来自 Husk，
**GPL-2.0-or-later**，与本包的 MIT 不兼容。若需要 iSH 那套 JIT 外部区方案，
请直接从上游获取并自行处理许可。

本包以 MIT 发布。
