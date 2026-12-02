# DDS: временный write-доступ к `C:\\DDS\\app`

Цель — разрешить текущему пользователю `fulledit` скопировать
release 1.1.90 в `C:\\DDS\\app`, не открывая весь диск `C:`.

## Вариант A — отдельная SMB-шара (рекомендуется)

Выполнить на target в **PowerShell от имени администратора**.

### 1. Проверить аккаунт и текущие права

```powershell
whoami
Get-LocalUser -Name "fulledit"
Get-SmbShare
icacls "C:\\DDS\\app"
```

Если `fulledit` — локальная учётка, используйте:

```powershell
$target = "$env:COMPUTERNAME\\fulledit"
```

Если доменная — `"$env:USERDOMAIN\\fulledit"`.

### 2. Сохранить исходный ACL

```powershell
icacls "C:\\DDS\\app" /save "C:\\DDS\\app_acl_backup.txt" /T /C
```

### 3. Создать временную шару только на каталог приложения

```powershell
if (-not (Get-SmbShare -Name "DDS_APP" -ErrorAction SilentlyContinue)) {
    New-SmbShare -Name "DDS_APP" -Path "C:\\DDS\\app" `
        -ChangeAccess $target `
        -Description "Temporary DDS deploy share"
} else {
    Grant-SmbShareAccess -Name "DDS_APP" -AccountName $target `
        -AccessRight Change -Force
}
```

`Change` достаточно для копирования файлов; `FullControl` не нужен.

### 4. Выдать NTFS-права на изменение

```powershell
icacls "C:\\DDS\\app" /grant "${target}:(OI)(CI)M" /T /C
```

### 5. Ограничить SMB текущим рабочим местом (опционально)

Если на target включён firewall:

```powershell
New-NetFirewallRule -DisplayName "DDS deploy SMB temporary" `
    -Direction Inbound -Protocol TCP -LocalPort 445 `
    -RemoteAddress 192.168.0.150 -Action Allow
```

### 6. Проверить с рабочего места

```bash
smbclient -A /home/amin/.smbcredentials //192.168.0.151/DDS_APP -c 'ls'
```

Должен открыться каталог `C:\\DDS\\app`.

## Вариант B — RDP под администратором

Если SMB-шара не подходит, войти на target по RDP под локальным
администратором и выполнить:

```powershell
# Проверить/добавить пользователя в Remote Desktop Users
Add-LocalGroupMember -SID S-1-5-32-555 -Member $target

# Выдать NTFS-права
icacls "C:\\DDS\\app" /grant "${target}:(OI)(CI)M" /T /C
```

RDP-пользователь должен иметь право останавливать/запускать службу.
Если он не администратор, одного RDP недостаточно.

Не добавляйте `fulledit` в группу Administrators только ради
копирования файлов — временная шара безопаснее.

## После deployment

Выполнить на target от администратора:

```powershell
Remove-SmbShare -Name "DDS_APP" -Force
icacls "C:\\DDS\\app" /remove:g $target /T /C
Remove-NetFirewallRule -DisplayName "DDS deploy SMB temporary" -ErrorAction SilentlyContinue
```

Если нужно восстановить исходный ACL:

```powershell
icacls "C:\\DDS" /restore "C:\\DDS\\app_acl_backup.txt" /C
```

## Важно

- До завершения backup
  `C:\\DDS\\app\\dds_base\\backups\\dds_backup_*.db.xz.json`
  не останавливать DDS.
- Не открывать `C$`/`D$` для всех.
- Права временные; после cutover удалить шару и ACE.
- Сам deployment выполнять по
  `D:\\doc\\DDS_CUTOVER\\DEPLOY-1.1.90.md`.
