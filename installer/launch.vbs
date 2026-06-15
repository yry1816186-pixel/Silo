' 思路 Silo 桌面启动器 (无控制台黑窗)
'
' 双击此文件即启动 Silo GUI, 不会弹出命令行窗口。
' 用 pythonw.exe (无控制台版 Python) 运行 silo 模块。
'
' 启动行为:
'   - 若已有 Silo 实例在跑, 则激活它的主窗口 (单实例)
'   - 若微信未运行且开启了联动, Silo 会自动带起微信
'
' 本启动器自包含: 自动定位 pythonw.exe, 无需用户配置环境变量。

Option Explicit

Dim fso, shell, pyDir, pythonw, siloRoot, cmd

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

' 1. 定位 silo 项目根目录 (本文件在 <root>/installer/ 下)
siloRoot = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))

' 2. 定位 pythonw.exe (无控制台版)
'    优先: 项目内 venv (.venv\Scripts\pythonw.exe)
'    其次: 系统 PATH 中的 pythonw
'    兜底: 常见安装路径
pythonw = ""
If fso.FileExists(siloRoot & "\.venv\Scripts\pythonw.exe") Then
    pythonw = siloRoot & "\.venv\Scripts\pythonw.exe"
Else
    On Error Resume Next
    pythonw = shell.ExpandEnvironmentStrings("%ProgramFiles%\Python312\pythonw.exe")
    If Not fso.FileExists(pythonw) Then
        pythonw = shell.ExpandEnvironmentStrings("%ProgramFiles%\Python311\pythonw.exe")
    End If
    If Not fso.FileExists(pythonw) Then
        pythonw = shell.ExpandEnvironmentStrings("%LocalAppData%\Programs\Python\Python312\pythonw.exe")
    End If
    ' 最后兜底: PATH 查找
    If Not fso.FileExists(pythonw) Then
        pythonw = "pythonw.exe"
    End If
    On Error GoTo 0
End If

' 3. 启动 (无窗口, 独立进程)
'    working directory 设为 siloRoot, 确保 src\silo 可被导入
cmd = """" & pythonw & """ -m silo"
shell.CurrentDirectory = siloRoot
' 设置 PYTHONPATH 让 src 目录可被 import
shell.Environment("Process").Item("PYTHONPATH") = siloRoot & "\src"
' 开发模式标记 (用 _dev_data 而非 %APPDATA%)
shell.Environment("Process").Item("SILO_DEV") = "1"

' Run: 0=隐藏窗口, False=不等待
shell.Run cmd, 0, False

Set shell = Nothing
Set fso = Nothing
