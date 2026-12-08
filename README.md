# OSRS Music

Every Old School RuneScape music track as MP3, with a searchable player page (`index.html`).

- `tracks.json`: track list built from the OSRS Wiki's Music track pages (name, unlock hint, length, composer...).
- `mp3/`: the tracks, converted from the wiki's .ogg files with ffmpeg and tagged.
- `scripts/fetch.py`: rebuilds both. Needs Python 3 and ffmpeg.

```
python3 scripts/fetch.py list             # refresh tracks.json
python3 scripts/fetch.py audio --limit 10 # convert 10 more tracks
python3 scripts/fetch.py audio            # convert everything not done yet
```

Music © Jagex Ltd. Unofficial fan resource; not affiliated with Jagex.
