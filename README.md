# SmartDohub

Minimal local demo for Douyin creator research.

## Run

Bootstrap a local virtual environment and rebuild the frontend:

```powershell
cd SmartDohub
.\bootstrap.ps1
.\run.ps1
```

If you only need to run the already-built backend:

```powershell
cd SmartDohub
python app.py
```

Open `http://127.0.0.1:8765`.

## Cookie extension setup

In `设置 -> 自动同步 Cookie`, click `一键打开已加载插件的 Edge`.
SmartDohub will start a dedicated Edge window with the local Cookie Sniffer
extension already loaded. Log in to Douyin or refresh Douyin in that window,
then click `检查 Cookie`.

If you want the extension installed into your normal Edge profile instead,
click `手动安装到当前 Edge`, enable developer mode on `edge://extensions/`,
and load the copied extension directory:

```text
SmartDohub\vendor\Douyin_TikTok_Download_API-main\chrome-cookie-sniffer
```

## Scope

- Collect recent public video metadata from a Douyin creator card share link, short URL, or user URL.
- Show locally collected creators.
- Show a creator's local video metadata list.
- Download one selected video only when the user clicks its download button.
- React + shadcn/ui component structure: Home, Authors, Creator Videos, Video Detail.
