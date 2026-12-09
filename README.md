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

## Cara menjalankan

```bash
pip install -r requirements.txt      # butuh ffmpeg di PATH
./run.sh                             # http://localhost:12000
```

`ffmpeg` harus terpasang (`apt-get install ffmpeg`). Tidak ada API key yang wajib:

- **Naskah** — model gratis `openai-fast` lewat Pollinations (bisa diganti ke OpenAI).
- **Gambar** — Pollinations `flux` (gratis, ±1 gambar/45 detik per IP) atau mode
  "latar sinematik instan" yang dibuat lokal dengan Pillow.
- **Suara** — `edge-tts` (gratis, puluhan bahasa, termasuk id-ID Ardi & Gadis).
- **Render** — ffmpeg lokal.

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

Waktu render kira-kira 1× durasi video untuk 1080p di CPU, ditambah waktu gambar
(±45 detik/babak pada kuota gratis).

## Konfigurasi (environment variable)

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `LLM_PROVIDER` | `auto` | `pollinations`, `openai`, `offline` |
| `LLM_MODEL` | `openai-fast` | Model chat |
| `LLM_API_KEY` / `LLM_BASE_URL` | – | Endpoint chat OpenAI-compatible lain |
| `POLLINATIONS_TOKEN` | – | Menghilangkan batas 45 detik/gambar |
| `IMAGE_PROVIDER` | `auto` | `pollinations`, `openai`, `procedural` |
| `OPENAI_API_KEY` | – | Dipakai untuk `gpt-image-1` + chat |
| `IMAGE_MIN_INTERVAL` | `46` | Jeda antar permintaan gambar (detik) |
| `MAX_SCENES` | `80` | Batas jumlah babak |

## API

| Method | Path | Fungsi |
| --- | --- | --- |
| `GET` | `/api/options` | Daftar suara, bahasa, gaya visual, rasio |
| `POST` | `/api/script` | Tulis naskah dari premis (tanpa render) |
| `POST` | `/api/jobs` | Mulai render (dari premis, naskah tempelan, atau naskah tersunting) |
| `GET` | `/api/jobs/{id}` | Status, progres, naskah, statistik |
| `GET` | `/api/jobs/{id}/download` | Unduh MP4 |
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

## Catatan penting

- Aplikasi ini membuat **cerita fiksi orisinal**. Jangan memakai footage film,
  drama, atau karakter milik orang lain: itu melanggar hak cipta dan bisa
  menurunkan kanal. Visual dibuat sendiri oleh model gambar.
- YouTube mewajibkan penanda konten sintetis/AI. Deskripsi yang dihasilkan sudah
  menyertakan disclaimer fiksi; tambahkan label "altered or synthetic content"
  saat mengunggah.
- Batas gratis Pollinations bersifat per IP dan bisa berubah. Untuk produksi rutin,
  isi `POLLINATIONS_TOKEN` atau `OPENAI_API_KEY`.
- Aplikasi ini tanpa autentikasi: jalankan di mesin/port privat, jangan diekspos
  ke internet terbuka.
