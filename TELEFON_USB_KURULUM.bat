@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PKG=com.diony.jarvis"
set "ADB=%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"

if not exist "%ADB%" (
    where adb >nul 2>nul
    if errorlevel 1 (
        echo [HATA] adb bulunamadi. Android Platform-Tools indirip PATH'e ekle:
        echo https://developer.android.com/tools/releases/platform-tools
        pause
        exit /b 1
    )
    set "ADB=adb"
)

echo ========================================================
echo   Dion Jarvis - Tek Tikla Telefon USB Kurulumu (v0.12.0)
echo ========================================================
echo.
echo [1/9] Telefonu USB ile PC'ye bagla. Ekranda cikan "USB hata ayiklamaya izin ver" penceresine TAMAM / IZIN VER de.
"%ADB%" wait-for-device

echo.
echo [2/9] Jarvis-beta.apk yukleniyor...
"%ADB%" install -r -g "%~dp0Jarvis-beta.apk"
if errorlevel 1 (
    echo [UYARI] Yukleme engellendi. Xiaomi'de Gelistirici seceneklerinde "USB uzerinden yukle" acik olmali.
)

echo.
echo [3/9] Android 13/15 "Kisitlanmis ayar" kilidi aciliyor...
"%ADB%" shell appops set %PKG% ACCESS_RESTRICTED_SETTINGS allow >nul 2>nul

echo.
echo [4/9] Mikrofon, Arama, Rehber ve Bildirim izinleri veriliyor...
set "PERM_FAIL=0"
for %%P in (
    android.permission.RECORD_AUDIO
    android.permission.CALL_PHONE
    android.permission.ANSWER_PHONE_CALLS
    android.permission.READ_PHONE_STATE
    android.permission.READ_CALL_LOG
    android.permission.READ_CONTACTS
    android.permission.POST_NOTIFICATIONS
) do (
    "%ADB%" shell pm grant %PKG% %%P >nul 2>nul
    if errorlevel 1 set "PERM_FAIL=1"
)
if "!PERM_FAIL!"=="1" (
    echo [NOT] Bazi izinler verilemediyse Xiaomi'de "USB hata ayiklama (Guvenlik ayarlari)" acik olmali; uygulama icinden de verebilirsin.
)

echo.
echo [5/9] WhatsApp Bildirim Erisimi aciliyor...
"%ADB%" shell cmd notification allow_listener %PKG%/com.diony.jarvis.whatsapp.WhatsappNotificationService >nul 2>nul

echo.
echo [6/9] Hoparlor Asistani (Erisilebilirlik) aciliyor...
set "ACC_COMP=%PKG%/com.diony.jarvis.telephony.JarvisAccessibilityService"
set "CUR_ACC="
for /f "delims=" %%A in ('"%ADB%" shell settings get secure enabled_accessibility_services') do set "CUR_ACC=%%A"
set "CUR_ACC=!CUR_ACC: =!"
if "!CUR_ACC!"=="" set "CUR_ACC=null"
echo !CUR_ACC! | findstr /C:"%ACC_COMP%" >nul
if errorlevel 1 (
    if /i "!CUR_ACC!"=="null" (
        set "NEW_ACC=%ACC_COMP%"
    ) else (
        set "NEW_ACC=!CUR_ACC!:%ACC_COMP%"
    )
    "%ADB%" shell settings put secure enabled_accessibility_services "!NEW_ACC!" >nul 2>nul
)
"%ADB%" shell settings put secure accessibility_enabled 1 >nul 2>nul

echo.
echo [7/9] Ustte goster ve pil tasarrufu istisnasi ayarlaniyor...
"%ADB%" shell appops set %PKG% SYSTEM_ALERT_WINDOW allow >nul 2>nul
"%ADB%" shell dumpsys deviceidle whitelist +%PKG% >nul 2>nul

echo.
echo [8/9] PC Beyin Koprusu dosyasi (jarvis-config.json) kontrol ediliyor...
set "TMP_CFG=%TEMP%\jarvis-config.json"
if exist "%TMP_CFG%" del /f /q "%TMP_CFG%"
curl -s -f -o "%TMP_CFG%" "http://127.0.0.1:8765/api/export-phone-config"
if exist "%TMP_CFG%" (
    for %%F in ("%TMP_CFG%") do if %%~zF GTR 20 (
        "%ADB%" push "%TMP_CFG%" /sdcard/Download/jarvis-config.json >nul
        echo [TAMAM] jarvis-config.json telefonun Indirilenler klasorune kopyalandi!
        echo Telefonda: Jarvis -> Kurulum -> Dosyadan Ice Aktar -> Indirilenler -> jarvis-config.json
    )
    del /f /q "%TMP_CFG%" >nul 2>nul
) else (
    echo [BILGI] PC Jarvis acik degil; once JARVIS_PC_BASLAT.bat acip dosyayi elle aktarabilirsin.
)

echo.
echo [9/9] Telefonda Jarvis aciliyor...
"%ADB%" shell monkey -p %PKG% -c android.intent.category.LAUNCHER 1 >nul 2>nul
echo.
echo Kurulum bitti! Hata olduysa KURULUM_REHBERI.md icindeki adimlari kontrol et.
pause
