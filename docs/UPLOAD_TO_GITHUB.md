# 上传到 GitHub

## 0. 先确认上传目录

请使用本目录 `fgo-skill-up-github` 作为仓库根目录，不要直接上传原来的 `fgo-skill-up`：

- 原目录里有 `.venv/`、`logs/`（含截图）、`processed.json`（运行记录）。
- 本目录已经整理为干净的仓库：只保留源码、运行脚本和说明文档；`.gitignore` 会排除 `.venv/`、`logs/`、`processed.json`。

## 1. 建议的仓库信息

- **仓库名**：`fgo-append-skill-automation`（也可以叫 `fgo-skill-up`）
- **About 描述（中文）**：  
  `FGO 国服（B 服）MuMu 12 追加技能自动强化：只处理 ★1–★3，按实际等级检查，自动开槽/强化，ADB 截图 + OCR，不修改游戏文件。`
- **About 描述（英文，可选）**：  
  `FGO CN append-skill automation for MuMu Player 12: 1-3★ only, actual-level checks, ADB screenshot + OCR.`
- **Topics**：`fgo`、`fate-grand-order`、`fate-grand-order-cn`、`mumu-player`、`adb`、`ocr`、`automation`、`python`、`bilibili`
- **默认分支**：`main`
- **License**：本目录带了一份 MIT 模板（`LICENSE`）。不想用 MIT 就删除 `LICENSE` 并自行选择。

## 2. 方式 A：网页上传（不用装 Git）

1. 登录 GitHub，点右上角 **+ → New repository**。
2. 填写仓库名和描述，选择 Public/Private。
3. **不要**勾选 “Add a README file / Add .gitignore / Choose a license”（本目录已经有这些文件，勾选会产生冲突）。
4. 点 **Create repository**。
5. 在空仓库页面点 **uploading an existing file**。
6. 打开本目录 `fgo-skill-up-github`，把里面的**文件和文件夹**拖进上传框（不是把整个文件夹拖进去）：
   - 应上传：`README.md`、`fgo_skill_max.py`、`run.cmd`、`setup.cmd`、`requirements.txt`、`processed.example.json`、`LICENSE`、`CHANGELOG.md`、`.gitignore`、`tools/`、`docs/`。
   - 不要上传：`.venv/`、`logs/`、`processed.json`、`__pycache__/`、截图。
7. 填写提交信息，例如：`Initial commit: FGO append skill automation`。
8. 点 **Commit changes**。
9. 到仓库右侧 **About** 编辑描述和 Topics。

> 网页上传不会事后应用 `.gitignore`。本目录本身已经不含被排除的文件；拖文件时确认没有把 `.venv` 或 `logs` 拖进去。

## 3. 方式 B：Git 命令行

先安装 Git for Windows，确认 `git --version` 能输出。

```powershell
cd "C:\path\to\fgo-skill-up-github"

git init
git add .
git status
git commit -m "Initial commit: FGO append skill automation"
git branch -M main

git remote add origin https://github.com/<你的GitHub用户名>/<仓库名>.git
git push -u origin main
```

推送前检查：

```powershell
git ls-files
git status --ignored --short
```

确认列表里没有 `.venv/`、`logs/`、`processed.json`。

### 认证方式

GitHub 的 HTTPS 推送不再接受登录密码，需要以下任意一种：

- **Personal Access Token（推荐）**：
  1. GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token。
  2. Repository access 选 Only select repositories，选中新仓库。
  3. Permissions 至少给 `Contents: Read and write` 和 `Metadata: Read`。
  4. `git push` 提示输入密码时，粘贴这个 token。
- **GitHub Desktop**：登录后直接发布仓库。
- **GitHub CLI**：
  ```powershell
  gh auth login
  gh repo create fgo-append-skill-automation --public --source=. --remote=origin --push
  ```
- **SSH**：配置 SSH key 后，remote 改为 `git@github.com:<用户>/<仓库>.git`。

如果推送被拒绝（例如远端已有 README）：

```powershell
git pull --rebase origin main
git push -u origin main
```

## 4. 上传后检查

- 仓库文件列表应包含：`README.md`、`fgo_skill_max.py`、`run.cmd`、`setup.cmd`、`requirements.txt`、`processed.example.json`、`tools/ocr_dump.py`、`docs/`、`CHANGELOG.md`、`LICENSE`、`.gitignore`。
- 不应包含：`.venv/`、`logs/`、`processed.json`、`__pycache__/`。
- README 能正常渲染，About 描述和 Topics 已填写。
- `LICENSE` 里的 `<YOUR NAME>` 已替换。
- 可选：在 Releases 里创建 `v1.0.0` 并写一句发布说明。

## 5. 提交信息 / Release 说明模板

- Commit：`Initial commit: FGO append skill automation`
- Release 标题：`v1.0.0 - 低星追加技能自动强化`
- Release 说明：  
  `首次发布：只处理 ★1–★3 从者，按实际等级检查追加技能，自动用从者币开槽，素材/QP 不足跳过；支持 ADB 自动识别、同名从者区分和列表底部退出。`
