# 拾光 · Shiguang Photo Manager

一个本地优先的 Windows 桌面照片管理工具，面向 **相机 RAW + JPEG** 混拍的照片库。  
照片始终留在原位置；拾光负责建立索引、缩略图、浏览、整理与查找，还提供可以亲手填写的 **「我的书架」** 与 **Life Journey**。

所有数据都在本机：不上传照片、不需要账号、没有遥测。

## 功能亮点

- **RAW / JPEG 混排浏览**：支持 Sony ARW、Canon CR2/CR3、Nikon NEF、DNG、RAF、ORF、RW2 等常见 RAW（基于 LibRaw / rawpy），以及 JPEG / PNG / WebP / TIFF / HEIC 等。右侧显示拍摄时间、相机、镜头、光圈、快门、ISO、焦距、分辨率等 EXIF 信息。
- **暖纸画廊界面**：暖白纸面、相纸卡片、实木书架；大图查看器使用深色影院底。
- **我的书架（手动分类）**：每一本书由你创建，不预置分类、不自动分类。书立在有真实投影的木搁板上，可替换照片封面或上传自定义图片、拖动取景、缩放并选择书脊颜色。
- **Life Journey**：每本书里可以写多篇带日期的 Life Journey 页面，支持标题自由填写、多字体混排、字号、加粗/斜体/下划线、对齐，还能把照片直接插在句子之间。插入的照片会同时收进这本书。
- **11 款随软件附带的免费字体**：霞鹜文楷 Lite、马善政毛笔楷书、龙藏、志莽行书、柳建毛草、站酷快乐体、站酷小薇体、站酷庆科黄油体、Great Vibes、Pacifico、Abril Fatface（均为 SIL OFL 1.1，详见下方许可）。
- **搜索与筛选**：按文件名、相机、镜头搜索；按 RAW / JPEG / 其他格式筛选；时间轴、收藏、最近导入、缺失文件视图。
- **收藏、评分、标签、相册/书籍批量操作**。
- **整理照片**：按拍摄日期分文件夹、按模板重命名；先预览清单、确认后移动、每次可撤销；绝不覆盖已有文件。
- **重复照片检测**：按文件大小 + 完整哈希判断内容完全相同的文件，只移出照片库记录，不删除磁盘原文件。
- **缺失文件重连**：文件被移动或改名后，重新扫描可凭快速指纹自动找回原记录并保留标签、收藏；也可手动重新定位。

## 快速开始

环境要求：**Windows 10/11（64 位）**、**Python 3.11 或更高版本**（使用 Python 3.13.11 开发与测试），首次安装依赖需要联网。

### 一键运行（Windows）

1. 下载或克隆本仓库到任意目录（路径可以包含中文）。
2. 双击 **`run.bat`**。
   - 首次启动会自动在项目目录创建 `.venv` 虚拟环境，并安装 `requirements.txt` 中的运行依赖（只安装运行所需包，不含开发/测试依赖）。
   - 安装完成后自动启动程序；之后再双击 `run.bat` 会直接打开。
3. 点左上角 **「＋ 导入文件夹」**，选择你的照片文件夹（只建立索引，不复制、不移动、不修改原文件）。
4. 想写 Life Journey：先新建一本书、加入照片，然后点开书 →「Life Journey」→「新建 Life Journey」。

> 首次安装依赖可能需要几分钟。若双击无反应，请在命令行运行 `.venv\Scripts\python.exe run.py` 查看输出，或查看 `data\logs\app.log`。  
> 需要手动安装时：
>
> ```powershell
> python -m venv .venv
> .\.venv\Scripts\python.exe -m pip install -r requirements.txt
> .\.venv\Scripts\python.exe run.py
> ```

## 数据放在哪里

首次运行后，项目目录下会出现本地数据目录 `data\`（已被 `.gitignore` 忽略，不会提交）：

- `data\library.db`：SQLite 照片库（索引、收藏、标签、书籍封面、Life Journey 内容）
- `data\cache\`：缩略图与预览图缓存（可随时清理，自动重建）
- `data\covers\`：书籍自定义封面的规范化副本
- `data\logs\`：运行日志

删除 `data\` 可以重置软件；**不会影响任何照片原文件**。备份 `data\` 即备份了标签、书籍封面和 Life Journey 内容。

## 隐私与文件安全

- 只读取你的照片原文件；不改照片、不上传、不联网同步。
- 「移出照片库」「移出书籍」「删除书籍」「删除重复项」都只改本地数据库，不删除照片原文件。
- 唯一会移动照片原文件的入口是「工具 → 整理照片」：执行前有清单预览，执行后可撤销。
- Life Journey 正文和照片引用保存在本地 SQLite（未加密）；如果记录隐私内容，请保护本机账户与 `data\` 目录。

## 随附字体与许可

Life Journey 内置 11 款免费字体，全部为 **SIL Open Font License 1.1（OFL-1.1）**；字体文件、版权信息与 OFL 全文位于 `src/photo_manager/resources/fonts/`，来源与说明见 [FONT_LICENSES.md](FONT_LICENSES.md)。这些字体可以随本软件一起使用与分发；默认正文另使用系统自带的微软雅黑。

第三方的开源贴纸素材调研记录在 [STICKER_RESEARCH.md](STICKER_RESEARCH.md)（目前仅调研，尚未内置）。

## 仓库内容

```
shiguang-photo-manager/
├─ run.bat / run.py            # 一键启动 / Python 入口
├─ requirements.txt            # 运行依赖（不含 pytest 等开发依赖）
├─ pyproject.toml
├─ README.md
├─ FONT_LICENSES.md            # 内置字体的来源与许可
├─ STICKER_RESEARCH.md         # 开源贴纸素材调研（尚未内置）
├─ src/photo_manager/
│  ├─ main.py / config.py
│  ├─ domain/                  # 数据模型与规则
│  ├─ core/                    # EXIF、RAW 解码、缩略图、哈希
│  ├─ infra/                   # SQLite、仓储、文件与任务
│  ├─ services/                # 入库、搜索、书籍封面、Life Journey、整理、查重
│  ├─ ui/                      # PySide6 界面、书架、Life Journey 编辑器/渲染器
│  └─ resources/fonts/         # 11 款 OFL 字体及许可原文
└─ tests/                      # pytest 测试源码（可选）
```

**不会提交的东西**：`.venv/` 安装环境、`data/` 个人照片库、缓存、临时文件、本地截图，以及任何个人照片。

## 从源码运行 & 测试（可选开发步骤）

```powershell
# 运行
.\.venv\Scripts\python.exe run.py

# 测试（pytest 不是运行依赖，仅开发时需要）
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
```

测试覆盖：EXIF 解析、增量扫描与改名重连、搜索、标签/书籍、整理与撤销、重复检测、书籍封面编辑、Life Journey 富文本与照片穿插、书架 UI 等；本次提交前在本机运行 **46 项全部通过**。

## 已知边界

- 主要在 Windows 11 上用 Python 3.13 / PySide6 6.12 开发测试；其他系统理论可运行，但未做验证。
- 为纯本地单用户工具，没有账号、云同步或移动端。
- 不做自动分类、人脸/场景识别，也不管理视频；分类只由你手动建书和收录。
- 同一张 RAW 与其 JPEG 会作为两条独立记录显示，不自动合并。
- 重复检测只判断字节内容完全相同，不做感知哈希或相似构图。
- Life Journey 的富文本保存在本地 HTML 中：暂不支持全文搜索、导出 PDF/Word、打印、文字颜色/高亮、表格、页内拖拽缩放照片；暂不支持贴纸/胶带装饰。
- 各品牌 RAW 解码取决于 LibRaw 的能力；ARW 已用真实 Sony 相机照片验证，其他品牌未逐一实测。

## 开源许可证

本项目应用代码以 **GNU General Public License v3.0（GPL-3.0-only）** 发布，Copyright (C) 2026 rockfreshman，完整条款见 [LICENSE](LICENSE)。

- 你可以自由使用、修改和再分发本软件，包括商业用途。
- 如果你向他人分发本软件或其修改版，必须以 GPL-3.0 公开完整对应源码、保留版权与许可声明，并让衍生作品同样采用 GPL-3.0；不得附加额外法律限制。
- 只在自己本地使用或修改、不对外分发时，没有公开源码的义务。

### 第三方作品与依赖

- 随软件附带的 11 款字体按 **SIL Open Font License 1.1** 分发，详见 [FONT_LICENSES.md](FONT_LICENSES.md)；系统字体（微软雅黑、楷体等）不随仓库分发。字体是独立第三方作品，其许可不因本项目采用 GPLv3 而改变。
- 运行依赖（PySide6-Essentials、Pillow、numpy、pillow-heif、rawpy、exifread）各自遵循其上游开源许可；其中 PySide6 提供 LGPLv3 / GPLv3 / 商业许可。它们不包含在本仓库中，由 `requirements.txt` / `pip` 单独安装。
