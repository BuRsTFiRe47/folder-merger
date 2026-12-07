# Folder Merger

[![CI](https://github.com/BuRsTFiRe47/folder-merger/actions/workflows/ci.yml/badge.svg)](https://github.com/BuRsTFiRe47/folder-merger/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-d94a4f.svg)](LICENSE)

**TR:** Neredeyse aynı klasörleri bulur, kopyaları temizler, farklı kalan dosyaları gösterir.
**EN:** Finds near-identical folders, cleans up copies and shows the files that differ.

![Folder Merger](docs/screenshot.png)

## Türkçe

### Özellikler
- Tek bir üst klasör seç; altındaki tüm klasörler birbiriyle karşılaştırılır
- İçerik bazlı karşılaştırma (boyut + hash)
- Adı benzeyen klasörleri (`Dragon` / `Dragon (1)`) birebir dosya kalmasa da eşleştirir
- Aynılık yüzdesine göre filtre (en az / en çok)
- Dosya durumu: **birebir aynı**, **içerik aynı** (resim pikselleri, zip/3mf içeriği, safetensors verisi, metin satır sonları), **değişmiş**, **sadece burada**
- İşlem: sil, kalan klasöre taşı, karşılığının yerine koy, dokunma
- Resim, metin ve video için yan yana önizleme
- Klasörde dosya kalırsa uyarır, boşalan klasörü kaldırır
- Silinenler çöp kutusuna gider; taşıma hiçbir dosyanın üzerine yazmaz
- Kapatıp açınca kaldığın yerden devam eder
- Türkçe / İngilizce, koyu / açık tema

### Kullanım
1. Üst klasörü seç → **Tara**
2. Gerekirse yüzde filtresini ayarla, bir klasör çifti seç
3. İşlemleri kontrol et (çift tıkla: önizleme) → **Uygula**

**Tamamen aynı olanları temizle** yalnızca listede görünen (filtreden geçen) çiftlerde çalışır.

### Kurulum
Windows: [Releases](https://github.com/BuRsTFiRe47/folder-merger/releases) sayfasından `FolderMerger-windows.zip` indir, aç, `FolderMerger.exe` çalıştır.

Kaynaktan (Python 3.10+):
```
git clone https://github.com/BuRsTFiRe47/folder-merger.git
cd folder-merger
run.bat        # Linux: ./run.sh
```

### Veriler nerede?
Programın kendi klasöründe; AppData kullanılmaz.

| Dosya | İçerik |
|---|---|
| `config.json` | ayarlar |
| `state.json` | tarama sonucu ve seçimlerin |
| `hashes.json` | hash önbelleği (tekrar taramayı hızlandırır) |
| `log.txt` | günlük |

## English

### Features
- Pick one parent folder; every folder under it is compared
- Content based comparison (size + hash)
- Also matches similarly named folders (`Dragon` / `Dragon (1)`) when no identical file is left
- Similarity percentage filter (min / max)
- File state: **identical**, **same content** (image pixels, zip/3mf contents, safetensors data, text line endings), **changed**, **only here**
- Action: delete, move into the kept folder, replace the counterpart, leave
- Side by side preview for images, text and video
- Warns when files remain, removes emptied folders
- Deletions go to the recycle bin; moving never overwrites a file
- Resumes where you left off
- Turkish / English, dark / light theme

### Usage
1. Pick the parent folder → **Scan**
2. Adjust the percentage filter if needed, select a folder pair
3. Check the actions (double-click: preview) → **Apply**

**Clean fully identical folders** only works on the pairs currently listed (passing the filter).

### Install
Windows: download `FolderMerger-windows.zip` from [Releases](https://github.com/BuRsTFiRe47/folder-merger/releases), unzip, run `FolderMerger.exe`.

From source (Python 3.10+):
```
git clone https://github.com/BuRsTFiRe47/folder-merger.git
cd folder-merger
run.bat        # Linux: ./run.sh
```

### Where is the data?
In the program's own folder; AppData is not used: `config.json`, `state.json`, `hashes.json`, `log.txt`.

## License / Lisans

[MIT](LICENSE)
