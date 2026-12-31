# 发布流程

开发在一个私有仓库里进行，公开仓库是它的副本。

1. **改版本号**：`core/forgehub_core/__init__.py`、`core/pyproject.toml`、`app/package.json`、`app/src-tauri/Cargo.toml`、`app/src-tauri/tauri.conf.json`。
2. **写更新记录**：`CHANGELOG.md` 中英文都写，日期写实际发布日；`docs/KNOWN_ISSUES.md` 删掉已经解决的。
3. **全部测试通过**，命令见 [DEVELOPMENT](../DEVELOPMENT.md)。
4. **看一遍上游**：`python tools/sources.py`，确认没有要紧的更新漏掉。
5. **打包**：`python tools/pack.py --zip`，得到 `release/Tela-Forgehub-win64.zip`，再算出 SHA-256。
6. **在干净的 Windows 上试**（Windows 沙盒即可）：解压、打开、走完首次配置、关掉。沙盒里没有显卡，出片要另找电脑试。
7. **覆盖更新试一次**：盖在旧版上，确认 `data`、`models`、`tela` 没被动过。
8. **同步公开仓库**：在副本里提交、推送。已经公开的提交不改写、不强推。
9. **发布**：标签 `vX.Y.Z`，附上压缩包和 `.sha256`；测试版勾选 pre-release。说明里必须写清：程序没有签名、音乐和配音要另外安装。
10. **下载回来核对** SHA-256，打开页面看图片和链接，在旧版里试「检查更新」。

## 打包时容易漏的
- C++ 运行库：开发机上都有，干净的 Windows 没有。`pack.py` 从 Visual Studio 的可再分发目录里取。
- 编译路径：Rust 会把编译者的文件夹写进程序，`pack.py` 用 `--remap-path-prefix` 去掉。
- README 里引用的图片和文档也要进包。
