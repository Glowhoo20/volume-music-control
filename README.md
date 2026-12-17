# VolumeMusicControl

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?style=flat-square&logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E?style=flat-square)](LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-0EA5E9?style=flat-square)](#hangi-s%C3%BCr%C3%BCm%C3%BC-kullanmal%C4%B1y%C4%B1m)
[![Idle CPU](https://img.shields.io/badge/Idle%20CPU-~0.00%25-10B981?style=flat-square)](#performans-ve-%C3%B6l%C3%A7%C3%BCmler)

**Klavyenizdeki medya ses tuşlarıyla Windows sistem sesine dokunmadan yalnızca Spotify ve YouTube Music sesini kontrol edin.**

VolumeMusicControl; oyun oynarken, görüşme yaparken veya çalışırken klavyedeki `Volume Up` / `Volume Down` (ve isteğe bağlı `Mute`) tuşlarını doğrudan aktif müzik uygulamasının WASAPI oturumuna yönlendiren, tamamen olay güdümlü (event-driven), ultra hafif bir Windows sistem tepsisi uygulamasıdır.

---

## Öne Çıkan Özellikler

- **Sadece Spotify & YouTube Music odaklı:** `Spotify`, `YouTube Music Desktop App`, `Pear Desktop` gibi masaüstü uygulamalarının yanı sıra Chrome, Edge, Brave, Opera, Vivaldi, Firefox ve Zen tarayıcılarında çalışan YouTube Music / Spotify sekmelerini ve PWA pencerelerini otomatik eşleştirir.
- **Sıfır boşta CPU (`~0,00%`):** Arka plan zamanlayıcısı (polling loop) kullanmaz; yalnızca siz ses tuşuna bastığınızda uyanır ve milisaniyeler içinde tekrar uykuya döner.
- **OSD'de canlı aktif şarkı gösterimi:** Ekranın alt orta kısmında odak çalmayan, tıklama geçiren (click-through) şık bir ses göstergesi açılır ve Windows SMTC üzerinden o an çalan şarkı/sanatçı adını anlık olarak gösterir.
- **`Shift + Ses Tuşu` ile anında sistem sesi:** Ana Windows sesini değiştirmek istediğinizde `Shift` tuşunu basılı tutmanız yeterli (değiştirilebilir: `Shift`, `Alt`, `Ctrl` veya `None`).
- **Tak-çalıştır kulaklık ve Bluetooth desteği:** Hoparlörden kulaklığa veya Bluetooth cihaza geçtiğinizde yeni varsayılan ses çıkış aygıtını yeniden başlatmaya gerek kalmadan anlık olarak algılar.
- **Sıfır harici bağımlılık:** Hem C# sürümü (Windows yerleşik `csc.exe`) hem Python sürümü (yalnızca standart kütüphane) herhangi bir ek paket veya kurulum gerektirmez.

---

## Performans ve Ölçümler

Gerçek sistem üzerinde yapılan ölçümler:

| Metrik | C# Native (`.exe`) | Python (`pythonw.exe`) |
| --- | --- | --- |
| **Boşta CPU Kullanımı** | `~0,00%` | `~0,00%` |
| **Bellek (Working Set)** | `~2,5 MB` | `~5,5 MB` |
| **İkili Dosya Boyutu** | `42 KB` | Kaynak betik (`.py` / `.pyw`) |
| **SMTC Önbellek İsabeti** | Anlık (olay güdümlü) | `0,002 ms` |
| **Arka Plan Taraması (Polling)** | Yok (0 zamanlayıcı) | Yok (0 zamanlayıcı) |

---

## Hangi Sürümü Kullanmalıyım?

Proje, farklı Windows güvenlik yapılandırmalarına uyum sağlamak için aynı özellik setini sunan **iki sürüm** içerir:

| Özellik | C# Native `.exe` (`src/` / GitHub Releases) | Smart App Control Uyumlu Python Sürümü (`py/` + `VolumeMusicControl.lnk`) |
| --- | --- | --- |
| **Çalışma Şekli** | Doğrudan tek dosya `VolumeMusicControl.exe` | Resmi Microsoft imzalı `pythonw.exe` üzerinden |
| **Görev Yöneticisi Adı** | `VolumeMusicControl` | `Python` *(tamamen normaldir — tüm kaynak kodu `py/` altında açıktır)* |
| **Gereksinim** | Python gerektirmez (Windows yerleşik .NET Framework 4.x) | Python 3.x (sıfır harici `pip` paketi) |
| **Windows 11 Akıllı Uygulama Denetimi (Smart App Control)** | İmzasız `.exe` olduğu için açık sistemlerde engellenebilir | **Tam uyumlu** — resmi imzalı `pythonw.exe` sayesinde engellenmez |
| **Derleme / Kurulum** | GitHub Releases'tan indir veya `.\build.ps1` ile derle | `.\create_shortcut.ps1` ile kısayol oluştur |

> **Özet:** Windows 11'de **Akıllı Uygulama Denetimi (Smart App Control)** açıksa **Python sürümünü**; kapalıysa veya Python kurmak istemiyorsanız **C# Native `.exe` sürümünü** tercih edin.

---

## Kurulum ve Kullanım

### Seçenek A: C# Native `.exe` Sürümü

1. **Hazır sürüm:** [GitHub Releases](../../releases) sayfasından `VolumeMusicControl.exe` (ve doğrulama için `VolumeMusicControl.exe.sha256`) dosyasını indirin.
2. **Veya kaynaktan kendiniz derleyin** (Windows yerleşik `csc.exe` kullanır, Visual Studio gerekmez):

```powershell
.\build.ps1
```

3. Oluşan `VolumeMusicControl.exe` dosyasına çift tıklayarak çalıştırın.

### Seçenek B: Smart App Control Uyumlu Python Sürümü

1. Proje kök dizininde PowerShell açıp masaüstü/klasör kısayolunu oluşturun:

```powershell
.\create_shortcut.ps1
```

2. Oluşan **`VolumeMusicControl.lnk`** kısayoluna çift tıklayın (veya `Start-Process .\VolumeMusicControl.lnk` çalıştırın). Uygulama tek örnek (single-instance) olarak arka planda başlar.

### Günlük Kullanım ve Tepsi Menüsü

- Uygulama çalıştığında sistem tepsisinde (sağ alt bildirim alanında) yeşil ses simgesi görünür.
- **Ses Aç / Kıs tuşları:** Eşleşen müzik uygulamasının sesini ayarlanan adım kadar (`%2`) değiştirir.
- **`Shift + Ses Tuşu`:** Windows ana sistem sesini normal şekilde değiştirir.
- **Tepsi Simgesine Tıklama (Sağ veya Sol Tık):**
  - En üst satırda o an eşleşen müzik uygulaması ve ses yüzdesi anlık olarak gösterilir.
  - **Aktif (Ses Tuşlarını Yakala):** Tuş yakalamayı geçici olarak açar/kapatır.
  - **Ses Göstergesi (OSD):** Ekrandaki kayan ses çubuğunu açar/kapatır.
  - **Sessize Alma Tuşunu da Yakala:** `Mute` tuşunu da müzik uygulamasına yönlendirir.
  - **Windows ile Başlat:** Oturum açıldığında otomatik başlatmayı (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`) tek tıkla açar/kapatır.
  - **Ayarları Aç / Ayarları Yenile:** `config.json` dosyasını açar ve yaptığınız değişiklikleri uygulamayı yeniden başlatmadan uygular.

---

## Yapılandırma (`config.json`)

Uygulama çalışma dizinindeki `config.json` dosyasını okur; dosya yoksa varsayılan değerlerle otomatik oluşturur. Örnek şablon için [`config.example.json`](config.example.json) dosyasını inceleyip `config.json` olarak kopyalayabilirsiniz.

| Alan | Varsayılan | Açıklama |
| --- | --- | --- |
| `StepPercent` | `2` | Her ses tuşu basımında değişecek yüzde (`1`–`100`). |
| `InterceptMute` | `false` | `true` ise `Mute` tuşunu da müzik uygulamasına yönlendirir. |
| `FallbackToSystemVolume` | `false` | `true` ise aktif müzik uygulaması bulunamadığında sistem sesini değiştirir. |
| `ShowOsd` | `true` | Ses değişiminde alt-orta OSD göstergesini açar/kapatır. |
| `ShowTrackInOsd` | `true` | OSD göstergesinde aktif çalan şarkı ve sanatçı adını (SMTC) gösterir. |
| `PassthroughModifier` | `"Shift"` | Sistem sesini değiştirmek için basılı tutulacak tuş (`"Shift"`, `"Alt"`, `"Ctrl"`, `"None"`). |
| `TargetProcesses` | `["spotify", "youtube music", ...]` | Doğrudan eşleştirilecek süreç adları / anahtar kelimeler. |
| `MatchBrowserByWindowTitle` | `true` | Tarayıcı ses oturumlarını açık pencere başlıklarına göre eşleştirir (Chrome/Edge PWA ve sekmeler için). |
| `BrowserProcesses` | `["chrome", "msedge", "brave", "opera", "vivaldi", "firefox", "zen"]` | Pencere başlığı taranacak tarayıcı süreçleri. |
| `BrowserWindowTitleKeywords` | `["youtube music", "spotify"]` | Tarayıcı pencere başlıklarında aranacak anahtar kelimeler. |

---

## Teknik Mimari

```text
Klavye (WH_KEYBOARD_LL)
   │  yalnızca VK_VOLUME_UP / DOWN / MUTE yakalanır (<1 ms geri dönüş)
   ▼
MTA İşçi İş Parçacığı (Event-Driven Queue, sıfır polling)
   ├──► WASAPI (IMMDeviceEnumerator → IAudioSessionManager2 → ISimpleAudioVolume)
   │       └─ Süreç adı + tarayıcı pencere başlığı eşleştirmesi (Audio Utility alt süreçleri dahil)
   └──► WinRT SMTC (combase.dll / GlobalSystemMediaTransportControlsSessionManager)
           └─ Aktif medya oturumundan şarkı/sanatçı bilgisi (önbellekli)
   ▼
Tıklama Geçiren (WS_EX_TRANSPARENT | WS_EX_NOACTIVATE) OSD + Sistem Tepsisi
```

- **Klavye Kancası (`WH_KEYBOARD_LL`):** Yalnızca ses tuşlarını dinler, ağır COM çağrılarını kanca iş parçacığında asla yapmaz; olayı hemen MTA işçisine aktarır.
- **WASAPI Oturum Yönetimi:** Varsayılan multimedya ses aygıtındaki aktif `IAudioSessionControl2` oturumlarını tarar ve yalnızca hedef müzik uygulamasının `ISimpleAudioVolume` arayüzünü günceller.
- **WinRT SMTC (`combase.dll`):** Harici WinRT paketi olmadan doğrudan yerel COM/WinRT aktivasyonu ile çalan parça bilgisini okur ve önbellekler.
- **Sıfır Polling:** Hiçbir arka plan döngüsü veya periyodik zamanlayıcı çalışmaz.

---

## Yükseltilmiş (Admin) Oyunlar ve UIPI Notu

Windows'un **UIPI (User Interface Privilege Isolation)** güvenlik kuralı nedeniyle, **Yönetici olarak (Run as Administrator)** çalışan tam ekran oyunlar veya uygulamalar odaktayken normal yetkili bir uygulamanın global klavye kancası (`WH_KEYBOARD_LL`) ses tuşlarını yakalayamaz. Böyle bir oyun oynarken ses tuşlarının müzik uygulamasını kontrol etmeye devam etmesini istiyorsanız VolumeMusicControl'ü de **Yönetici olarak çalıştırmanız** gerekir.

---

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında lisanslanmıştır. Copyright © 2026 Tuğrahan Yılmaz.
