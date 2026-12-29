# Life Journey 贴纸 / 装饰素材开源调研

调研日期：2026-12-28。目标：为 Life Journey 书页寻找可免费、合法随软件使用的贴纸、胶带、邮戳、涂鸦类素材。
**本轮只做调研，没有下载或内置任何贴纸包；等你决定用哪一类后再接入选型/素材管线。**

## 结论先说

**有，而且足够多。** 尤其适合我们「暖纸手账」气质的有四类：

1. **手账贴纸类**：SadOne Stickers（MIT，234 枚手绘切图 PNG）、Trazo（MIT，100 枚蜡笔风 SVG）、SabrinaBedjera/sticker-library（CC0，375 枚透明 PNG、14 个主题，AI 生成）。
2. **手绘人物/涂鸦**：Open Doodles、Open Peeps（均为 CC0，可自由改色/重组，无需署名）。
3. **成体系的 emoji 贴纸**：Microsoft Fluent Emoji（MIT）、Noto Emoji（字体 OFL-1.1 / 多数图像 Apache-2.0）最适合省心；Twemoji（图形 CC-BY 4.0）与 OpenMoji（CC BY-SA 4.0）好看但带署名/相同方式共享义务。
4. **印章/符号类小图标**：Tabler Icons（MIT，7,074 个 SVG）与 Phosphor Icons（MIT，多字重含填充/双色）可做“邮戳、日期印、箭头、小符号”等线稿风装饰。

最省事的起步组合（如果后面要内置）：**SadOne + Trazo + Open Doodles/Open Peeps + 少量 Fluent Emoji**；许可都是 MIT / CC0，随软件附带许可文本即可。

---

## 一、手账贴纸与手绘装饰（最贴合 Life Journey）

| 素材库 | 内容与风格 | 格式 / 规格 | 许可与义务 | 适配评价 |
|---|---|---|---|---|
| **SadOne Stickers** · [jyummy/sadone](https://github.com/jyummy/sadone) | 234 枚手账贴纸，13 类：丝带标题 30、和纸胶带 7、邮票邮戳 9、吊牌书签 25、标签 7、分隔线 16、边框底板 11、花环角饰 8、符号箭头 10、日期计划 6、对话气泡 6、涂鸦小图 28、生活图标 71。由真实手绘素材图自动切出，保留原笔画，透明底、边缘轻羽化 | 透明 PNG，原始分辨率约 150–300px | **MIT** © gguioo；随附 MIT 声明即可，可商用/修改/再分发 | **首选**。直接是中文手账风，胶带、丝带标题、邮票、分隔线都有，尺寸也正好适合 400–800px 宽的 Life Journey 书页；无需二次绘制 |
| **Trazo** · [AdityaKodez/trazo](https://github.com/AdityaKodez/trazo) · [trazo.akoder.xyz](https://trazo.akoder.xyz/) | 100 枚蜡笔手绘风 SVG 贴纸：海洋生物、猫、文具、食物、爱心、箭头、星星、云朵、庆祝/强调符号；蜡笔颗粒质感，可实时改色，支持批量下载 SVG/PNG，npm `trazo-stickers` | 纯矢量 SVG（可转任意尺寸 PNG） | **MIT** © Aditya Ojha；随附声明即可 | 很适合做“手绘蜡笔涂鸦”风格；矢量可重新着色成我们的陶土橙/暖棕调。Qt 富文本不直接渲染 SVG，接入时需要预渲染为透明 PNG（约 256–512px） |
| **Sticker Library** · [SabrinaBedjera/sticker-library](https://github.com/SabrinaBedjera/sticker-library) · [在线画廊](https://sabrinabedjera.github.io/sticker-library/) | 375 枚透明底贴纸，14 个主题：Cozy Home 34、Cottagecore 22、Girly Pop 18、Study Club 24（水彩书桌）、Cat Cafe 23、RPG 27、Deep Sea 32、Mission Control 22、Pixel 34、Spa 18、Witchy 19、Streetwear 17、Desktop 12、Ransom Letters 73。有 `sprites.json` 索引（名称/主题/风格/标签/尺寸），方便做贴纸选择器 | 透明 PNG，多数 150–700px；有缩略 webp | **CC0 1.0**（公共领域，无需署名、可商用/修改/出售成品） | 数量大、风格杂，适合“贴纸杂物箱”；作者说明是 **AI 生成后再抠图**（平台要求时应标注 AI 生成），少量自动抠图边缘略毛糙。如不喜欢 AI 素材可跳过 |
| **Open Doodles** · [opendoodles.com](https://www.opendoodles.com/)（Pablo Stanley） | 约 30+ 张手绘涂鸦人物、动作、物件与组合；黑白线条 + 蜜桃色块，风格松弛夸张，可改色/重组 | 官网提供 SVG、PNG（下载 zip） | **CC0 1.0**（可复制、修改、混搭、商用，无需署名） | 作为“手绘涂鸦贴纸”非常合适：人物、动作可以贴在 Life Journey 页角；线条风格与我们暖纸画廊很搭。不属于成套 emoji，更像手绘插画剪贴 |
| **Open Peeps** · [openpeeps.com](https://www.openpeeps.com/)（Pablo Stanley） | 可自由拼装的手绘人物库（发型、脸、身体、姿势、服装可组合），黑白线稿；社区有 DiceBear 等开源实现 | 官网下载 SVG / PNG（部件与组合） | **CC0 1.0**（可商用、无需署名） | 适合做“小人贴纸”与封面插画；如果用户想要自己的日记角色，可以选发型/表情生成贴纸。接入成本比 SadOne 高一点（需要选部件合成） |

## 二、成体系的 Emoji 贴纸

| 素材库 | 内容与风格 | 格式 / 规格 | 许可与义务 | 适配评价 |
|---|---|---|---|---|
| **Microsoft Fluent Emoji** · [microsoft/fluentui-emoji](https://github.com/microsoft/fluentui-emoji) | 微软现代 3D/扁平表情库，约 1,500+ 个 emoji 主题（按英文名分目录），风格圆润友好；每个主题有多种风格资源 | 仓库内为 SVG/PNG 资源（3D、Color、Flat、High Contrast 等，按目录实际提供为准） | **MIT** © Microsoft；随附 MIT 许可声明 | 最省心的大而全表情包之一，几乎覆盖所有情绪/食物/旅行/节日；现代 3D 质感与暖纸页面结合会很出彩，建议先挑选一部分（如 100–200 个）内置而不必全量打包 |
| **Noto Emoji** · [googlefonts/noto-emoji](https://github.com/googlefonts/noto-emoji) | Google 的开源 emoji：全量 Unicode 彩色/黑白表情；官网提供 2D 彩色 SVG/PNG、黑白字形等，视觉标准清晰 | SVG/PNG（仓库 `png/128` 等目录）；另有 COLR/CBDT 字体 | 官方 README：**字体目录为 SIL OFL 1.1**；**工具与多数图像资源为 Apache 2.0**（需保留 NOTICE/许可）；旗帜公共领域 | 覆盖全、色彩中性百搭，适合“什么都能找到一枚”的基础贴纸库；与 Fluent 二选一或互补即可 |
| **Twemoji** · [jdecked/twemoji](https://github.com/jdecked/twemoji) | 经典扁平 Twitter Emoji（Unicode RGI 全量），设计简洁统一 | SVG 与多种 PNG 尺寸（72×72 等） | **图形 CC-BY 4.0**（© Twitter, Inc. and contributors），**代码 MIT**；需在 About/README 或软件关于页署名 | 扁平控首选；义务简单但要加署名页。与 Fluent/Noto 的立体感相比更“平面图标” |
| **OpenMoji** · [hfg-gmuend/openmoji](https://github.com/hfg-gmuend/openmoji) · [openmoji.org](https://openmoji.org/) | HfG 设计学院的开源 emoji 项目，手绘描边+高饱和配色，艺术感最强，是“手账贴纸”气质最接近的 emoji 套系；提供彩色与黑白 | SVG、PNG（618×618 与 72×72） | **CC BY-SA 4.0**（图形；代码 LGPL-3.0）：必须署名 + 相同方式共享（衍生作品也要 CC BY-SA） | 视觉效果最适合我们的书页，但 **ShareAlike** 对内置/修改有额外合规成本；若用它，单独设“素材署名”页并避免修改图形；商用前请仔细确认 |

## 三、可用于“印章 / 小涂鸦”的图标库

| 素材库 | 内容与风格 | 格式 / 规格 | 许可与义务 | 适配评价 |
|---|---|---|---|---|
| **Tabler Icons** · [tabler/tabler-icons](https://github.com/tabler/tabler-icons) | 7,074 个统一 24×24 网格的 SVG 图标（5,699 描边 + 1,375 填充），线宽 2px，可调描边粗细/颜色 | SVG（另有图标字体、PNG 240px） | **MIT** | 适合做咖啡杯、相机、太阳、小旗、图钉、日期印记、箭头等小符号；配合陶土色可像印章。不是“贴纸插画”，更适合功能/符号装饰 |
| **Phosphor Icons** · [phosphor-icons/core](https://github.com/phosphor-icons/core) | 约 1,200+ 图标（README 示例 “1237 more”），提供 Thin/Light/Regular/Bold/Fill/Duotone 多种字重 | SVG | **MIT** © Phosphor Icons | 圆润、友好、可填充；做“橡皮章”“印章式小图标”比 Tabler 更可爱一些 |

## 四、不建议直接内置（许可需谨慎）

- **shuo-s-feng/washi-tape-assets**（和纸胶带素材库）：20 款胶带、228 个精修图案，扫描整理很精美；但 README 明确写“素材版权归原权利人所有，仓库未另行授予商用或再分发许可”。除非获得作者/版权方许可，否则**不能**直接内置。
- **带真实品牌、动漫角色、明星、影视/游戏 IP 的贴纸包**，以及 Pinterest / 小红书 / 微博 转载的“免费贴纸”：版权来源不明，即便 GitHub 可下载也不等于可商用。
- **仓库没有 LICENSE 文件**的项目：默认保留所有权利，不应当作开源素材使用。
- **Washi 胶带 / 手账扫描素材**常常是购买自 KING JIM/HITOTOKI 等品牌、或他人付费素材包，只能个人使用，禁止随软件再分发。

## 五、许可速查（内置到软件时要做的事）

| 许可 | 能否商用/修改 | 需要保留的内容 |
|---|---|---|
| CC0 1.0（Open Doodles、Open Peeps、SabrinaBedjera 贴纸） | 可以，无需署名 | 无强制义务；可自愿感谢作者。AI 生成素材按平台要求如实标注 |
| MIT（SadOne、Trazo、Fluent Emoji、Tabler、Phosphor） | 可以 | 在 `THIRD_PARTY_NOTICES` / 设置-关于-许可页保留版权声明与 MIT 许可全文 |
| Apache 2.0（Noto Emoji 多数图像） | 可以 | 保留 LICENSE/NOTICE、声明修改（如有），附带许可文本 |
| CC BY 4.0（Twemoji 图形） | 可以 | 署名（About 页 / README / 许可页），注明是否修改 |
| CC BY-SA 4.0（OpenMoji） | 可以 | 署名 + 衍生图形同样 CC BY-SA；允许商用但需评估传染性条款 |
| 无许可 / 禁止再分发（如上述 washi 扫描库） | 依作者单独授权 | 不内置，或先联系作者取得明确书面许可 |

## 六、放到 Life Journey 里的接入设想（等你确认后再做）

1. **贴纸库数据**：`resources/stickers/` 按类别存放透明 PNG（或 SVG 预渲染 PNG）；`stickers.json` 记录 id、名称、类别（胶带 / 邮戳 / 表情 / 涂鸦 / 印章）、tags、来源、许可、原始作者；只打包精选子集（比如 150–300 枚），避免软件体积暴涨。
2. **交互**：编辑器工具栏新增「贴纸」按钮（与「插入照片」并列）；打开贴纸选择器，分类/搜索/最近使用；点选后插到正文光标处（复用现有 `QTextImageFormat` 行内图像机制，但使用 `sticker:<id>` 资源协议，与照片区分）。支持大小档位、翻转/旋转（或预设角度）、可撤销；不修改原图。
3. **持久化**：Life Journey 的 HTML 中引用 `sticker:ID`；现有数据库结构无需大改，只需保证贴纸资源随包分发；若以后要全副武装再做贴纸专门表、贴纸方案等。
4. **许可合规**：设置/关于里增加「第三方素材与字体许可」页；应用启动时在应用数据目录或软件包内保留许可文本。
5. **风格落地建议**：
   - 纸页底纹/胶带用 **SadOne** 的和纸胶带 + 丝带标题 + 邮票；
   - 手绘涂鸦/猫/食物/箭头用 **Trazo**（MIT，矢量、可改色成陶土橙/暖棕）；
   - 人物/动作大贴纸用 **Open Doodles / Open Peeps**（CC0）；
   - 通用情绪/节日用 **Fluent Emoji（MIT）** 精选子集；
   - 若要“印章感”的线稿小图，用 **Tabler / Phosphor（MIT）** 改色生成 PNG。

## 七、本轮核对过的来源

- SadOne：<https://github.com/jyummy/sadone>（README 记载 234 枚 PNG / 13 类 / MIT）
- Trazo：<https://github.com/AdityaKodez/trazo>（README 记载 100 枚蜡笔 SVG / MIT）
- Sticker Library：<https://github.com/SabrinaBedjera/sticker-library>（README 记载 375 枚 PNG / 14 主题 / CC0 / AI 生成）
- Open Doodles：<https://www.opendoodles.com/>（Pablo Stanley；CC0）
- Open Peeps：<https://www.openpeeps.com/>（Pablo Stanley；CC0）
- Microsoft Fluent Emoji：<https://github.com/microsoft/fluentui-emoji>（仓库 LICENSE 为 MIT；assets 目录按 emoji 名称分文件夹）
- Noto Emoji：<https://github.com/googlefonts/noto-emoji>（README：字体 OFL-1.1，工具与多数图像 Apache 2.0，旗帜公共领域）
- Twemoji：<https://github.com/jdecked/twemoji>（README：代码 MIT、图形 CC-BY 4.0，需要署名）
- OpenMoji：<https://github.com/hfg-gmuend/openmoji>（README / FAQ：图形 CC BY-SA 4.0，代码 LGPL-3.0）
- Tabler Icons：<https://github.com/tabler/tabler-icons>（README：7,074 个 SVG，MIT）
- Phosphor Icons：<https://github.com/phosphor-icons/core>（README：MIT）
- 和纸胶带素材库（不推荐直接内置）：<https://github.com/shuo-s-feng/washi-tape-assets>（README 声明未另行授予商用/再分发许可）
