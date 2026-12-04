# simple video to ascii

turn any video into colored ascii art that plays right in your terminal, sound included.

you give it a video, it gives you back one python file. run that file and the video plays as ascii. that's it.

## how to use

1. install python and [ffmpeg](https://ffmpeg.org/download.html)
2. run `pip install numpy`
3. double click `ascii.pyw` (or run `python video2ascii.py`)
4. hit browse, pick your video, hit convert
5. hit play

the file you get (`ascii_yourvideo.py`) works on its own. send it to a friend and they just run `python ascii_yourvideo.py`, no installs needed.

## works with

mp4, webm, gif, mov, mkv, avi, png, jpg and pretty much anything else ffmpeg can open.

## settings

- **width** – how many characters wide. bigger looks sharper
- **mode** – `symbols` is colored symbols on black. `filled` adds the color behind each symbol too, so it's brighter
- **quality** – `exact` keeps every color perfect. `small` makes the file about half the size and you won't see the difference
- **audio** – untick it if you don't want sound

## command line

if you'd rather skip the window:

```
python video2ascii.py myvideo.mp4 --width 200
python ascii_myvideo.py
```

extra stuff: `--mode filled`, `--quality small`, `--no-audio`. when playing: `--loop`, `--no-audio`. press ctrl+c to stop.

## tips

- use windows terminal, vs code or any modern terminal so the colors show up right
- if the video is wider than your window it opens a bigger one by itself
