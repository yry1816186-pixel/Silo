' 思路 Silo 桌面启动器 (无控制台黑窗)
'
' 双击此文件即启动 Silo GUI, 不会弹出命令行窗口。
'
' 修复: VBScript 的 WshShell.Environment("Process") 修改不会传递给
' shell.Run 启动的子进程, 导致 PYTHONPATH 丢失 → import silo 失败 →
' pythonw 静默崩溃。改用 cmd /c 在同一 shell 里 set + start, 确保环境
' 变量真正被子进程继承。

Option Explicit

Dim fso, shell, pyDir, pythonw, siloRoot, cmdLine

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

' 1. 定位 silo 项目根目录 (本文件在 <root>/installer/ 下)
siloRoot = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))

' 2. 定位 pythonw.exe (无控制台版)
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
    If Not fso.FileExists(pythonw) Then
        pythonw = "pythonw.exe"
    End If
    On Error GoTo 0
End If

' 3. 用 cmd /c 包装: 在同一 cmd 进程里 set 环境变量, 再用 start /B 无窗口启动 pythonw
'    这样环境变量必然被子进程继承 (VBScript Environment 对象的修改不会传递,
'    但 cmd 内联 set 会在该 cmd 会话内生效, start 继承它)
'
'    Bug 修复 (头号故障): 原来这里设了 SILO_DEV=1, 会让应用读写 <项目>/_dev_data/
'    而不是用户的 %APPDATA%/silo/。从桌面快捷方式启动时, 真实数据库在
'    %APPDATA%/silo/silo.db, 而 SILO_DEV 模式下读到的是空的 _dev_data/,
'    导致界面"内容空白"。生产快捷方式绝不能开 SILO_DEV。
cmdLine = "cmd /c set PYTHONPATH=" & siloRoot & "\src" & _
          " && cd /d """ & siloRoot & """" & _
          " && start """" /B """ & pythonw & """ -m silo"

' Run: 0=隐藏窗口 (cmd 本身也不可见), False=不等待
shell.Run cmdLine, 0, False

Set shell = Nothing
Set fso = Nothing
