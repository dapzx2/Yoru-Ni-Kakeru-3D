# Yoru ni Kakeru 3D MMG - Project Notes & Master Spec

## 1. Target Render Architecture (Google Colab Linux NVIDIA T4)
- **Primary Render Target:** Google Colab Linux with NVIDIA T4 GPU (16 GB VRAM), Blender 4.5.9 LTS, `BLENDER_EEVEE_NEXT`.
- **Local Laptop Policy:** Laptop lokal (`C:\Users\Dava\Kuliah\LAST SEM\Remotion\_tools\blender\blender.exe`) HANYA digunakan untuk `--mode probe` dan `py_compile`. JANGAN render video atau sequence di laptop lokal.
- **Cross-OS Path Rule:** Seluruh script wajib memakai path relatif berbasis `Path(__file__).resolve()`. Dilarang keras hardcode path Windows (`C:\...`) atau separator `\` pada logika file.
- **Colab Render Presets (`--quality`):**
  - `colab_preview`: `854x480`, `30 fps` (`2,640` frames), `6 TAA samples`, `use_raytracing = True`, `use_motion_blur = True` (`shutter = 0.45`), volumetric ringan (cepat diaudit, mendukung 3-4 worker paralel via `--workers` atau `--start-frame`/`--end-frame` + auto skip-existing).
  - `colab_final`: `1920x1080` native, `60 fps` (`5,280` frames), `40 TAA samples`, `use_raytracing = True`, `use_motion_blur = True` (`shutter = 0.45`), high-res soft shadows, GTAO/GI penuh, volumetric fog/god rays.

## 2. Hard Visual & Typography Standards
- **Official Nina Ai / MV "Yoru ni Kakeru" Color Palette:**
  - Coral-Pink: `#F06277`
  - Cyan-Mint: `#5EC2C6`
  - Deep Midnight Indigo: `#141638`
  - Twilight Rose-Violet: `#B84B8C`, `#6F3A82`, `#FF6E94`
  - **ZERO oranye kusam** (hindari warna langit/lampu oranye keruh kecokelatan di scene atap maupun kamar).
- **Zero Em-Dash Rule:** Dilarang menggunakan karakter em-dash (`U+2014`) di mana pun (teks 3D, End Title, subtitle, kode, komentar, maupun dokumentasi). Gunakan tanda hubung biasa `-` atau pemisah baris.
- **Zero DITHERED Materials:** Seluruh material transparan wajib menggunakan `BLENDED` (atau `OPAQUE` untuk objek padat) dengan shadow-ray bypass yang benar.
- **Strict 2-Font Cap (Tracked in Git):**
  - `blender/assets/fonts/ShipporiMincho-ExtraBold.ttf` (baris emosional / puitis / serif hero)
  - `blender/assets/fonts/PlusJakartaSans-ExtraBold.ttf` (baris ritmis / modern / UI / subtitle)
- **Cinema / Hollywood 3D Quality Bar:**
  - Contact shadow nyata pada semua properti meja/lantai (jam weker, pot, kaki meja, kursi).
  - Ambient Occlusion (GTAO/GI), refleksi metalik & kaca fisik pada teks 3D dan permukaan arsitektur.
  - Material PBR pada aset CC0 gratis wajib memakai roughness/normal/specular map realistis (hapus kesan plastik/lilin murahan).
  - Efek bloom/glow sinematik merata dan terkendali (AgX color management, anti-clipped glare).
  - UV seluruh layar, kalender, dan Jumbotron wajib proporsional 1:1 sesuai aspek rasio sumber (zero stretch).
- **Kinetic Typography & Camera Standards:**
  - Kamera halus sinematik berbasis kurva bezier/spline easing proper (bebas patah, bebas mendongak liar, bebas menembus lantai).
  - Efek **cahaya berjalan sinkron per-huruf / per-kata (gaya Spotify)** pada lirik 3D berbasis timestamp `words` di `data/lyrics.json`.
  - Koreografi gerak teks 3D bervariasi antar-frasa (ZERO redundansi) dengan tetap mempertahankan kedalaman 3D latar belakang.

## 3. Master Bug & Overhaul Tracker (VLC Review 00:00 - 01:28)

### Act I (00:00 - 00:22) - Overhaul Batch 1 (Opsi A Bookend Portal)
- `[00:00 - 00:03] Opening Studio`: Menggunakan **MacBook Pro 92k vertex CC0 asli** (`blender/assets/cc0/macbook_pro/macbook-source.glb`) dengan UV layar YouTube 1:1 proporsional (`0.00%` stretch), pancaran cahaya layar lembut ke keyboard & meja walnut, contact shadow menempel rapat (`0.000m` float), dan kamera Asymmetric Speed Graph.
- `[00:04 - 00:08] Kamar Act I`: Desain kamar 1K Jepang dengan pencahayaan & material PBR realistis (palet indigo/coral-pink/cyan-mint), wide cinematic sweep mengalir, dan **`include_laptop=False`** agar tidak ada duplikasi laptop dengan opening (MacBook 92k yang sama muncul kembali sebagai Portal 2 Apple Music di Act III).
- `[00:09 - 00:16] Kota Malam`: Hidupkan kembali **layar visualisasi menyala pada fasad gedung-gedung kota** (UV 1:1 proporsional), tambahkan neon bloom & volumetric atmosfer malam sesuai palet resmi MV (coral-pink `#F06277`, cyan-mint `#5EC2C6`, deep midnight indigo `#141638`). Perbaiki mesh/spacing/keterbacaan huruf `"Kimi ni"` (`00:11`) yang sebelumnya pecah, dan terapkan light sweep berjalan + koreografi 3D variatif.
- `[00:17 - 00:22] Atap Senja`: Kunci palet senja **rose-pink / magenta / twilight violet** resmi MV (hapus oranye kusam), serta pastikan posisi, arah pandang, dan eksposur akhir `22.20s` menyambung mulus ke Act II tanpa transisi patah.

### Act II (00:22 - 00:40) - Overhaul Batch 2 (Next)
- `[00:24] Transisi Eclipse -> Rotunda`: Perbaiki transisi patah di `00:24` agar perpindahan exposure & geometri mengalir mulus.
- `[00:25] Kamera Masuk Rotunda`: Perbaiki jalur kamera di `00:25` yang sempat patah/mendongak liar.
- `[00:26 - 00:32] Rotunda Kalender`: Perbaiki UV panel kalender agar 1:1 proporsional tanpa stretch, naikkan PBR & refleksi RT T4.
- `[00:39] Makro Air`: Upgrade shader, geometri, dan refleksi RT T4 pada shot air `00:39` agar tampak seperti air sinematik nyata.
- `[00:40] Hapus Cincin Pink`: Hapus efek cincin pink yang mengganggu pada transisi `00:40` menuju Act III.

### Act III (00:40 - 01:07) - Overhaul Batch 3 (Next)
- `[00:40 - 00:44] Apple Music UI`: Ganti keterangan ukuran file `9.5 MB` menjadi `48.2 MB` Lossless agar autentik.
- `[00:47 - 00:52] Karakter Jatuh 2.5D`: Ganti deformasi mesh jelly/plenger pada karakter jatuh menjadi **bone/armature rig proper** agar gerak tubuh, anggota gerak, rambut, dan pakaian terasa terstruktur alami.
- `[00:53 - 01:03] Apple Music Lyrics Panel`: Ubah lirik panel Apple Music menjadi **Romaji-only tanpa Kanji** agar tajam, bersih, dan konsisten dengan keseluruhan MV.
- `[00:52 - 01:07] Kamar Zero-G & Sanctuary`: Upgrade lighting, volumetric, RT reflections, dan Spotify light sweep per-kata.

### Act IV (01:07 - 01:28) - Overhaul Batch 4 (Next)
- `[01:07 - 01:18] Clockwork Sanctuary`: Aktifkan full T4 raytracing reflections, volumetric god rays, Spotify light sweep per-kata, dan variasi koreografi 3D.
- `[01:18 - 01:25] Live Arena Jumbotron`: Perbaiki UV Jumbotron agar **16:9 proporsional 1:1** (zero stretch).
- `[01:25 - 01:28] End Title`: Hapus em-dash (`U+2014`) dari teks End Title (`YOASOBI` / `Yoru ni Kakeru`).

## 4. Heavy Assets Layout for Google Colab
Upload folder aset berat berikut SATU KALI ke Google Drive: `Drive Saya/YoruNiKakeru_Colab/assets/` (struktur mencerminkan root proyek agar tinggal di-symlink / copy ke repo hasil `git clone`):
- `audio/audio_v3.wav` (24.17 MB)
- `audio/sfx/*.wav` (40.65 MB, opsional jika dipakai untuk sound design)
- `blender/assets/cc0/` (100.85 MB - HDRI + model CC0)
- `blender/assets/textures/mv_clips/` (86.65 MB)
- `blender/assets/textures/am_sing_frames/` (93.19 MB)
- `blender/assets/textures/am_sing_lyrics/` (80.51 MB)
