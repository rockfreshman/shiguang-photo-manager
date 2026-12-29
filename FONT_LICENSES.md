# 随软件附带的免费字体与许可

Life Journey 编辑器里的装饰字体全部是 **SIL Open Font License 1.1（OFL-1.1）** 授权的免费开源字体，
允许免费使用、复制、合并、发布与再分发（包括随商业软件一起分发），但字体本身不得单独出售，
且必须保留版权与许可声明。字体文件未作修改，原始许可全文保存在
`src/photo_manager/resources/fonts/licenses/`（每个字体一个 `*-OFL.txt`）。

获取日期：2026-12-26。Google Fonts 字体取自 `github.com/google/fonts` 的 `ofl/` 目录；
霞鹜文楷 Lite 取自 `lxgw/LxgwWenKai-Lite` 仓库（经 jsDelivr CDN 下载）。

| 字体（中文名） | 字体族名 | 风格 / 在 Life Journey 里的用途 | 源文件 | 许可 |
|---|---|---|---|---|
| 霞鹜文楷 Lite | `LXGW WenKai Lite` | 温润书卷气，适合长文正文 / 常驻手写风正文 | `LXGWWenKaiLite-Regular.ttf`（13.9 MB） | OFL-1.1，`LXGWWenKaiLite-OFL.txt` |
| 马善政毛笔楷书 | `Ma Shan Zheng` | 饱满毛笔楷书，适合心情短句、落款 | `MaShanZheng-Regular.ttf`（5.9 MB） | OFL-1.1，`MaShanZheng-OFL.txt` |
| 龙藏体 | `Long Cang` | 潇洒行书手写 | `LongCang-Regular.ttf`（5.2 MB） | OFL-1.1，`LongCang-OFL.txt` |
| 志莽行书 | `Zhi Mang Xing` | 连笔行书，小诗 / 摘抄 | `ZhiMangXing-Regular.ttf`（4.1 MB） | OFL-1.1，`ZhiMangXing-OFL.txt` |
| 柳建毛草 | `Liu Jian Mao Cao` | 狂草花体（最花哨，适合少量字） | `LiuJianMaoCao-Regular.ttf`（5.0 MB） | OFL-1.1，`LiuJianMaoCao-OFL.txt` |
| 站酷快乐体 | `ZCOOL KuaiLe` | 圆润俏皮的手账字 | `ZCOOLKuaiLe-Regular.ttf`（1.5 MB） | OFL-1.1，`ZCOOLKuaiLe-OFL.txt` |
| 站酷小薇体 | `ZCOOL XiaoWei`（部分平台注册名：`站酷小薇体`） | 清瘦文艺的印刷感 | `ZCOOLXiaoWei-Regular.ttf`（6.3 MB） | OFL-1.1，`ZCOOLXiaoWei-OFL.txt` |
| 站酷庆科黄油体 | `ZCOOL QingKe HuangYou` | 粗圆复古招牌字，适合强调 | `ZCOOLQingKeHuangYou-Regular.ttf`（8.3 MB） | OFL-1.1，`ZCOOLQingKeHuangYou-OFL.txt` |
| Great Vibes | `Great Vibes` | 英文连笔花体，适合英文标题 / 短句 | `GreatVibes-Regular.ttf`（0.46 MB） | OFL-1.1，`GreatVibes-OFL.txt` |
| Pacifico | `Pacifico` | 圆润复古的英文手写 | `Pacifico-Regular.ttf`（0.33 MB） | OFL-1.1，`Pacifico-OFL.txt` |
| Abril Fatface | `Abril Fatface` | 时装杂志式英文粗衬线装饰 | `AbrilFatface-Regular.ttf`（0.07 MB） | OFL-1.1，`AbrilFatface-OFL.txt` |

另外，编辑器的默认正文字体使用系统自带的 **微软雅黑 UI（Microsoft YaHei UI）**，不随软件再分发；
Life Journey 标题、品牌字样与空状态大标题使用的楷体同样来自系统字体（优先 `STKaiti` / `KaiTi`）。

## 来源链接

- Google Fonts 仓库：<https://github.com/google/fonts>
  - Ma Shan Zheng：<https://fonts.google.com/specimen/Ma+Shan+Zheng>
  - Long Cang：<https://fonts.google.com/specimen/Long+Cang>
  - Zhi Mang Xing：<https://fonts.google.com/specimen/Zhi+Mang+Xing>
  - Liu Jian Mao Cao：<https://fonts.google.com/specimen/Liu+Jian+Mao+Cao>
  - ZCOOL KuaiLe：<https://fonts.google.com/specimen/ZCOOL+KuaiLe>
  - ZCOOL XiaoWei：<https://fonts.google.com/specimen/ZCOOL+XiaoWei>
  - ZCOOL QingKe HuangYou：<https://fonts.google.com/specimen/ZCOOL+QingKe+HuangYou>
  - Great Vibes：<https://fonts.google.com/specimen/Great+Vibes>
  - Pacifico：<https://fonts.google.com/specimen/Pacifico>
  - Abril Fatface：<https://fonts.google.com/specimen/Abril+Fatface>
- 霞鹜文楷 Lite：<https://github.com/lxgw/LxgwWenKai-Lite>（SIL OFL 1.1）

如只需要纯文本 Life Journey而不希望加载这些字体，可从 `src/photo_manager/resources/fonts/` 移除对应 TTF 文件，
软件会自动跳过缺失字体，Life Journey 正文仍以系统雅黑显示/编辑，已保存的字体族名保持原样。
