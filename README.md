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

Versi statis berjalan penuh di browser tanpa server: naskah dari AI gratis, latar
sinematik digambar dengan canvas, narasi lewat Web Speech API, subtitle karaoke,
dan rekaman `.webm` via MediaRecorder.

Naskah memakai salah satu penyedia gratis: **FreeLLMAPI** (router lokal, satu
unified key untuk puluhan kuota), **Gemini**, **Groq** (kunci gratis dari Google AI
Studio / Groq Console), atau **Ollama** lokal yang tidak butuh kunci sama sekali.
Kunci ditempel di halaman dan disimpan di `localStorage` hanya jika Anda mencentang
"Ingat kunci & alamat di browser ini"; kunci dikirim langsung dari browser ke
penyedianya, tidak lewat server mana pun. Tanpa kunci, halaman menawarkan cerita
contoh lokal supaya alur putar/rekam tetap bisa dicoba.

Panel **Latar · gambar** mengikuti penulis naskah: pilihan "Ikuti penulis naskah"
memakai gambar dari penyedia yang sama — FreeLLMAPI lewat
`POST /v1/images/generations` (`response_format: b64_json`) atau Gemini lewat
`gemini-2.5-flash-image`. Babak yang gagal tetap digambar prosedural, jadi video
tidak pernah batal.

**https://antonocik.github.io/storyreel-studio/**

Berkasnya ada di `docs/index.html` (satu file, tanpa build step). Yang tidak bisa
dilakukan di browser: `edge-tts` (suara ikut terekam), gambar AI, dan `ffmpeg`
(MP4/thumbnail final) — itu tetap butuh aplikasi Python di bawah.

## Cara menjalankan

```bash
export GEMINI_API_KEY=...            # https://aistudio.google.com/apikey
./run.sh                             # http://localhost:12000
```

`run.sh` menyiapkan `.venv` + dependensi dan memasang `ffmpeg` bila belum ada, jadi
aman dijalankan di container yang baru dibangun. Kunci API bisa ditulis di file
`.env` (lihat `.env.example`), misalnya `GEMINI_API_KEY=...`.

Provider dipilih otomatis dan semuanya gratis:

- **Naskah** — Ollama lokal bila sedang jalan (tanpa kunci), lalu Gemini
  `gemini-3.5-flash` bila `GEMINI_API_KEY` ada, lalu Groq bila `GROQ_API_KEY` ada,
  lalu FreeLLMAPI bila routernya hidup dan `FREELLM_API_KEY` diisi.
  Isi `LLM_FALLBACK` (mis. `gemini`) agar naskah tetap jalan saat provider utama
  menolak permanen — kegagalan permanen langsung dialihkan tanpa menunggu retry.
- **Gambar** — FreeLLMAPI `/v1/images/generations`, satu gambar per babak dengan
  rasio mengikuti format video; kalau router menolak, otomatis jatuh ke
  "latar sinematik instan" yang digambar lokal dengan Pillow. `IMAGE_PROVIDER=gemini`
  memakai `gemini-2.5-flash-image` bila Anda lebih suka kunci Google sendiri.
- **Suara** — `edge-tts` (gratis, puluhan bahasa, termasuk id-ID Ardi & Gadis).
- **Render** — ffmpeg lokal.

## Penulis naskah: semua gratis

Tidak ada langganan dan tidak ada Pollinations. Urutan `LLM_PROVIDER=auto`:

1. **Ollama lokal** — tanpa kunci sama sekali. Pasang dari ollama.com, jalankan
   `ollama serve`, lalu `ollama pull qwen2.5:14b` (default, ±9 GB; prosa Indonesia
   paling rapi, ±8 menit untuk 2 babak pendek di CPU 4 core). Kalau mesin terbatas,
   `OLLAMA_MODEL=qwen2.5:7b` (±4,7 GB, ±6 tok/detik) jauh lebih cepat meski prosanya
   lebih kasar.
2. **Gemini** (`GEMINI_API_KEY`, kuota gratis tanpa kartu kredit dari
   aistudio.google.com/apikey) — paling cepat untuk naskah panjang.
3. **Groq** (`GROQ_API_KEY`, kuota gratis dari console.groq.com/keys).
4. **FreeLLMAPI** (`FREELLM_BASE_URL` + `FREELLM_API_KEY`, router gratis milik Anda) —
   lihat bagian di bawah.

## FreeLLMAPI: puluhan kuota gratis di balik satu endpoint

[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi) adalah router yang
menggabungkan puluhan kuota gratis (Google, Groq, Cerebras, Mistral, OpenRouter,
Cloudflare, dan puluhan lainnya) menjadi satu endpoint `OpenAI-compatible`.
Sekali pasang, aplikasi ini bisa memakainya seperti provider lain:

Jalankan routernya di mesin atau VPS Anda, buka dasbornya, isi kunci provider gratis
di halaman Keys, lalu salin "unified key" dari header halaman itu.

Lalu di `.env`, sebutkan alamat instance Anda sendiri:

```bash
LLM_PROVIDER=freellm
FREELLM_BASE_URL=https://alamat-router-anda/v1
FREELLM_API_KEY=freellm-xxxxxxxx
# FREELLM_MODEL=kilo-auto/free                (auto:fast, auto:smart, atau id model)
# FREELLM_MODELS=gpt-oss-20b,gpt-oss-120b     (cadangan bila model ditolak)
IMAGE_PROVIDER=freellm                        # gambar juga lewat router
```

`FREELLM_BASE_URL` sengaja tidak punya nilai bawaan: kosong berarti provider ini
tidak dipakai dan tidak ada host yang dihubungi. Aplikasi tidak pernah menebak
alamat router Anda.

`kilo-auto/free` adalah model yang paling jarang ditolak; alias `auto:*` boleh
dipakai tetapi bisa mendarat di model yang tidak menerima permintaan biasa.
Router itu sendiri sudah failover antar provider. Kalau routernya mati, aplikasi
langsung berpindah ke provider berikutnya di rantai tanpa menunggu retry.

Versi statis di GitHub Pages bisa memakai router yang sama — tempel alamat instance
Anda di kolom "Alamat router" — tetapi router harus mengizinkan origin halaman:
tambahkan `https://antonocik.github.io` ke `DASHBOARD_ORIGINS` di `.env` router.
Kalau routernya di komputer yang sama dengan browser, setujui juga permintaan akses
jaringan lokal Chrome. Di aplikasi Python tidak ada keduanya karena router dipanggil
oleh server.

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

Waktu render kira-kira 1× durasi video untuk 1080p di CPU, ditambah ±4–10 detik per
babak untuk gambar AI dari router.

## Konfigurasi (environment variable)

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `LLM_PROVIDER` | `auto` | `auto`, `ollama`, `gemini`, `groq`, `freellm`, `offline` |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Server Ollama lokal (tanpa kunci) |
| `OLLAMA_MODEL` | `qwen2.5:14b` | Model Ollama untuk naskah (`qwen2.5:7b` lebih cepat) |
| `GROQ_API_KEY` | – | Kunci Groq (kuota gratis) |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Model Groq |
| `FREELLM_BASE_URL` | *(kosong)* | Alamat instance FreeLLMAPI Anda; kosong = provider mati |
| `FREELLM_API_KEY` | – | Unified key dari dasbor FreeLLMAPI |
| `FREELLM_MODEL` | `kilo-auto/free` | `auto`, `auto:fast`, `auto:smart`, atau id model |
| `FREELLM_MODELS` | `gpt-oss-20b,gpt-oss-120b` | Cadangan model, dipisah koma |
| `FREELLM_IMAGE_MODEL` | `auto` | Model gambar di router (`/v1/images/generations`) |
| `GEMINI_API_KEY` | – | Kunci Google AI Studio (kuota gratis); juga mengaktifkan gambar AI |
| `GEMINI_TEXT_MODEL` | `gemini-3.5-flash` | Model penulis naskah Gemini |
| `GEMINI_IMAGE_MODEL` | `gemini-2.5-flash-image` | Model gambar per babak |
| `GEMINI_IMAGE_SIZE` | – | `1K`/`2K`/`4K` bila model mendukung |
| `GEMINI_THINKING_BUDGET` | `0` | Token "thinking" untuk naskah; `0` = mati |
| `LLM_FALLBACK` | – | Provider cadangan bila provider utama menolak permanen |
| `IMAGE_PROVIDER` | `freellm` | `freellm`, `gemini`, `procedural`; `auto` = freellm lalu Gemini lalu prosedural |
| `IMAGE_MIN_INTERVAL` | `7` | Jeda antar permintaan gambar (detik) |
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
| `layanan penulis naskah sedang sibuk (HTTP 503)` | endpoint naskah gratis sedang down/penuh | aplikasi sudah mencoba ulang otomatis (6s→12s→24s→45s) lalu pindah model; kalau tetap gagal, tunggu ±1 menit atau pasang `GEMINI_API_KEY` |
| `kuota penulis naskah penuh (HTTP 402)` | batas gratis 1 balasan/45 detik per IP | aplikasi menunggu sesuai petunjuk server lalu melanjutkan; naskah panjang akan terasa lambat |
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
