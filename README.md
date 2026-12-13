# StoryReel Studio

Aplikasi web untuk membuat video cerita panjang bergaya kanal *story recap* —
seperti video "film recap" berdurasi 1–2 jam: narasi bersuara, visual sinematik,
subtitle terbakar, musik latar, chapter, thumbnail, dan deskripsi YouTube siap tempel.

Masukkan satu premis cerita, aplikasi akan menulis naskahnya, membuat gambar tiap
babak, membangkitkan suara narator, lalu merender MP4 lewat ffmpeg.

## Yang dihasilkan

| Berkas | Isi |
| --- | --- |
| `video.mp4` | Video final (H.264 + AAC, 1080p / 1080×1920 / 1080×1080) |
| `thumbnail.jpg` | Thumbnail 1280×720 dengan judul |
| `subtitles.srt` | Subtitle untuk diunggah ke YouTube |
| `description.txt` | Deskripsi + chapter otomatis + hashtag |
| `metadata.json` | Judul, logline, tag, durasi, resolusi, daftar chapter |
| `audio/music.mp3` | Musik latar yang dipakai di video |

Tombol **Paket .zip** mengunduh semua berkas di atas sekaligus dalam satu arsip,
dan tombol **↻** di riwayat render mengulang render dengan setelan yang sama.
Opsi **Sorot kata** membuat subtitle bergaya karaoke: kata yang sedang dibaca
berwarna emas, kata lain tetap putih.

## Gaya visual

Delapan preset (lihat `STYLES` di `app/config.py`): Period Drama, Chinese Village
Drama, Modern Thriller, Dark Fantasy, Watercolor Storybook, **Cinematic Realism**
(modern, cahaya alami), **Classic Noir** (hitam-putih), dan **Neon Sci-Fi**
(cyberpunk). Tiap preset membawa prompt gambar untuk model gambar dan palet warna untuk
latar prosedural, jadi hasilnya tetap konsisten tanpa kunci gambar.

## Coba di browser (GitHub Pages)

Versi statis berjalan penuh di browser tanpa server: naskah dan latar dari
Pollinations, narasi lewat Web Speech API, subtitle karaoke yang menyorot kata
yang sedang diucapkan (barisnya ikut bergulir seperti karaoke), dan rekaman lewat
MediaRecorder. Pilihan **Musik latar** di sebelah **Suara narasi** bisa
dimatikan (**Hilangkan suara latar**) agar rekaman hanya berisi subtitle. Tombol
**Unduh video** di sebelah **Putar** merekam seluruh cerita lalu menyimpan **MP4** (H.264/AAC) di Chrome 111+, Edge, dan Safari;
Firefox dan browser lama belum bisa merekam MP4, jadi berkasnya disimpan sebagai
`.webm`. Klik kedua mengunduh ulang berkas yang sama tanpa merekam lagi. Pilihan **Suara narasi** (otomatis, perempuan, laki-laki,
lainnya) memakai suara Web Speech yang terpasang di sistem; bila jenis itu tidak
ada, halaman memilih suara terdekat dalam bahasa yang sama.

Naskah dan gambar memakai **Pollinations** — 100% gratis, tanpa kunci, tanpa
pendaftaran, dan tanpa kartu kredit. Batas gratisnya satu balasan dan satu gambar
tiap 45 detik, jadi latar disiapkan bergiliran. Tidak ada kunci yang disimpan di
browser. Bila Pollinations menolak, halaman menawarkan cerita contoh lokal dan
latar prosedural supaya alur putar/rekam tetap bisa dicoba.

Panel **Latar · gambar** memakai `GET https://image.pollinations.ai/prompt/...`
dengan `width`, `height`, `nologo`, dan `seed`. Babak yang gagal tetap digambar
prosedural, jadi video tidak pernah batal.

**https://antonocik.github.io/storyreel-studio/**

Berkasnya ada di `docs/index.html` (satu file, tanpa build step). Yang tidak bisa
dilakukan di browser: `edge-tts` (suara ikut terekam) dan `ffmpeg` (MP4/thumbnail
final) — itu tetap butuh aplikasi Python di bawah.

## Cara menjalankan

```bash
./run.sh                             # http://localhost:12000
```

`run.sh` menyiapkan `.venv` + dependensi dan memasang `ffmpeg` bila belum ada, jadi
aman dijalankan di container yang baru dibangun. Tidak ada API key yang perlu diisi:
semua AI memakai Pollinations yang anonim dan gratis.

Semua AI gratis dan tanpa kunci:

- **Naskah** — Pollinations `POST https://text.pollinations.ai/openai`
  (OpenAI-compatible), model `openai-fast`.
- **Gambar** — Pollinations `GET https://image.pollinations.ai/prompt/{prompt}`, satu
  gambar per babak dengan rasio mengikuti format video; babak yang ditolak otomatis
  jatuh ke "latar sinematik instan" yang digambar lokal dengan Pillow.
- **Suara** — `edge-tts` (gratis, puluhan bahasa, termasuk id-ID Ardi & Gadis).
- **Render** — ffmpeg lokal.

## Penulis naskah & gambar: Pollinations

Pollinations adalah satu-satunya backend AI: gratis, tanpa pendaftaran, tanpa kartu
kredit, dan tanpa API key. Batas anonimnya satu balasan teks dan satu gambar tiap
45 detik per IP; aplikasi menunggu `Retry-After` alih-alih langsung gagal.

`LLM_PROVIDER` menerima `pollinations` (default) atau `offline` (tempel naskah
sendiri tanpa memanggil jaringan). Nilai lama seperti `gemini`, `groq`, `freellm`,
atau `ollama` otomatis dialihkan ke `pollinations`.

Endpoint bisa diarahkan ke instance sendiri lewat `POLLINATIONS_TEXT_URL`,
`POLLINATIONS_MODELS_URL`, dan `POLLINATIONS_IMAGE_URL`. `POLLINATIONS_MODELS`
berisi daftar model cadangan (dipisah koma) bila model utama ditolak.

`.env` dibaca dengan `override=True`, jadi nilai di file itu selalu menang atas
variabel yang kebetulan masih diekspor di shell.

## Alur produksi

```
premis ─▶ outline (judul, logline, karakter, gaya visual, daftar chapter)
        ─▶ narasi per batch 3 babak (dengan konteks babak sebelumnya)
        ─▶ gambar per babak (AI / prosedural)
        ─▶ TTS per babak + word boundary untuk subtitle
        ─▶ tiap babak jadi klip Ken Burns (zoom/pan halus)
        ─▶ concat ─▶ musik ambient + ducking ─▶ subtitle ASS dibakar ─▶ MP4
```

Chapter di deskripsi memakai waktu asli hasil render, bukan perkiraan.

## Lama video

Durasi ≈ `jumlah babak × kata per babak ÷ 155 kata/menit`.

| Target | Babak | Kata/babak |
| --- | --- | --- |
| 8 menit | 8 | 150 |
| 30 menit | 20 | 230 |
| 60 menit | 32 | 290 |
| 120 menit | 40 | 465 (naikkan `max` slider di server) |

Waktu render kira-kira 1× durasi video untuk 1080p di CPU, ditambah ±45 detik per
babak untuk gambar AI Pollinations (batas gratis), atau nyaris nol bila memakai
`IMAGE_PROVIDER=procedural`.

## Konfigurasi (environment variable)

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `LLM_PROVIDER` | `pollinations` | `pollinations` atau `offline` (tanpa jaringan) |
| `POLLINATIONS_TEXT_URL` | `https://text.pollinations.ai/openai` | Endpoint naskah (OpenAI-compatible) |
| `POLLINATIONS_MODELS_URL` | `https://text.pollinations.ai/models` | Endpoint daftar model untuk cek koneksi |
| `POLLINATIONS_MODEL` | `openai-fast` | Model penulis naskah |
| `POLLINATIONS_MODELS` | *(kosong)* | Model cadangan, dipisah koma |
| `POLLINATIONS_IMAGE_URL` | `https://image.pollinations.ai/prompt` | Endpoint gambar per babak |
| `POLLINATIONS_IMAGE_MODEL` | *(kosong)* | Model gambar; kosong = bawaan endpoint |
| `POLLINATIONS_REFERRER` | `storyreel-studio` | Parameter `referrer` yang dikirim ke endpoint gambar |
| `LLM_FALLBACK` | – | `offline` bila ingin berhenti alih-alih memanggil jaringan |
| `IMAGE_PROVIDER` | `pollinations` | `pollinations` atau `procedural` |
| `IMAGE_MIN_INTERVAL` | `45` | Jeda antar permintaan gambar (detik), mengikuti batas gratis |
| `MAX_SCENES` | `80` | Batas jumlah babak |
| `FFMPEG_DIR` | – | Folder berisi biner `ffmpeg`/`ffprobe` statis bila sistem tidak punya |

## API

| Method | Path | Fungsi |
| --- | --- | --- |
| `GET` | `/api/options` | Daftar suara, bahasa, gaya visual, rasio |
| `POST` | `/api/script` | Tulis naskah dari premis (tanpa render) |
| `POST` | `/api/reference` | Baca struktur video YouTube (judul, babak, tempo) lewat yt-dlp |
| `POST` | `/api/jobs` | Mulai render (dari premis, naskah tempelan, atau naskah tersunting) |
| `GET` | `/api/jobs/{id}` | Status, progres, naskah, statistik |
| `GET` | `/api/jobs/{id}/download` | Unduh MP4 |
| `GET` | `/api/jobs/{id}/bundle` | Unduh semua berkas (MP4, SRT, thumbnail, deskripsi, metadata, musik) dalam satu `.zip` |
| `POST` | `/api/jobs/{id}/rerun` | Render ulang memakai setelan job lama |
| `DELETE` | `/api/jobs/{id}` | Hapus hasil render; kalau masih jalan, render dihentikan lalu dibersihkan |
| `GET` | `/files/{id}/{berkas}` | Akses berkas hasil |

Contoh:

```bash
curl -X POST localhost:12000/api/jobs -H 'Content-Type: application/json' -d '{
  "premise": "Gadis yatim menemukan tambak ikan terlupakan dan mengubah nasib keluarga nelayan.",
  "language": "id", "scenes": 8, "words_per_scene": 150,
  "style": "period-drama", "aspect": "16:9", "voice": "id-ID-GadisNeural",
  "image_mode": "ai", "burn_subtitles": true
}'
```

### Referensi YouTube (yt-dlp)

Tempel tautan video panjang yang gayanya ingin ditiru, lalu tekan **Analisa** di
panel 1. yt-dlp hanya membaca metadata — video tidak diunduh:

```bash
curl -X POST localhost:12000/api/reference -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/watch?v=L-uIvle6HzE"}'
```

Balasannya berisi judul, kanal, durasi, daftar babak (judul + detik mulai) dan
`blueprint`: jumlah babak, detik per babak, serta perkiraan kata per babak pada
155 kata/menit. Tombol **Pakai struktur ini** menyetel jumlah babak dan panjang
narasi ke rasio referensi, dan judul babaknya dikirim sebagai `outline` ke
`/api/script` supaya LLM mengikuti eskalasi cerita yang sama.

`with_captions: true` menambahkan pembacaan transkrip otomatis untuk mengukur
tempo bicara asli (lebih lambat, butuh satu berkas subtitle tambahan).

## Kalau render gagal

| Pesan | Penyebab | Tindakan |
| --- | --- | --- |
| `layanan Pollinations sedang sibuk (HTTP 503)` | endpoint naskah gratis sedang down/penuh | aplikasi sudah mencoba ulang otomatis (6s→12s→24s→45s) lalu pindah model; kalau tetap gagal, tunggu ±1 menit |
| `batas gratis Pollinations terpakai (HTTP 402)` | batas gratis 1 balasan dan 1 gambar/45 detik per IP | aplikasi menunggu `Retry-After` lalu melanjutkan; naskah panjang akan terasa lambat |
| `ffmpeg, ffprobe tidak ditemukan` | container di-rebuild | `./run.sh` (coba apt, lalu ffmpeg statis lewat pip) atau `apt-get install ffmpeg` |
| halaman tidak terbuka / 503 dari browser | server belum jalan | jalankan `./run.sh`, cek `curl localhost:12000/api/health` |

Naskah yang lebih pendek dari permintaan juga sering disebabkan batas 402 di atas:
aplikasi memperpanjang babak yang terlalu pendek, dan sekarang menunggu lalu
mengulang, bukan menyerah.

## Tes

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q              # cepat: naskah, subtitle, API, seni prosedural
RUN_E2E=1 .venv/bin/python -m pytest -q    # tambah satu render sungguhan (±30 detik)
```

## Catatan penting

- Aplikasi ini membuat **cerita fiksi orisinal**. Jangan memakai footage film,
  drama, atau karakter milik orang lain: itu melanggar hak cipta dan bisa
  menurunkan kanal. Visual dibuat sendiri oleh model gambar.
- YouTube mewajibkan penanda konten sintetis/AI. Deskripsi yang dihasilkan sudah
  menyertakan disclaimer fiksi; tambahkan label "altered or synthetic content"
  saat mengunggah.
- Kuota gambar gratis terbatas; kalau router menolak sebuah babak, aplikasi
  memakai latar sinematik lokal supaya render tetap selesai.
- Aplikasi ini tanpa autentikasi: jalankan di mesin/port privat, jangan diekspos
  ke internet terbuka.
