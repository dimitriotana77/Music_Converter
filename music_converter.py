
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from urllib.parse import urlparse
import threading
import queue

import yt_dlp
import imageio_ffmpeg


# ==========================================
# 1. პარამეტრები
# ==========================================

APP_TITLE = "YouTube Music Converter"

FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()

home = Path.home()

documents_options = [
    home / "OneDrive" / "Dokumente",
    home / "OneDrive" / "Documents",
    home / "Documents",
    home / "Dokumente"
]

DOCUMENTS = next(
    (p for p in documents_options if p.exists()),
    home
)

OUTPUT_FOLDER = DOCUMENTS / "Music_MP3"
OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)

events = queue.Queue()
busy = False


# ==========================================
# 2. YouTube ბმულის შემოწმება
# ==========================================

def valid_link(link):

    try:
        parsed = urlparse(link.strip())
        host = parsed.netloc.lower().split(":")[0]

        allowed = {
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
            "music.youtube.com",
            "youtu.be"
        }

        return (
            parsed.scheme in ("https", "http")
            and host in allowed
        )

    except Exception:
        return False


# ==========================================
# 3. Playlist-ის წაკითხვა
# ==========================================

def read_playlist_worker(link):

    options = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "ignoreerrors": True,
        "playlistend": 100
    }

    try:

        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(link, download=False)

        if not info:
            raise Exception("Playlist ვერ მოიძებნა.")

        entries = info.get("entries")

        if entries is None:
            entries = [info]

        songs = [
            item.get("title", "უცნობი სათაური")
            for item in entries
            if item
        ]

        events.put(("playlist", songs))

    except Exception as error:
        events.put(("error", str(error)))


def check_link():

    link = link_entry.get().strip()

    if not valid_link(link):
        messagebox.showwarning(
            "ბმულის შეცდომა",
            "ჩასვი სწორი YouTube ვიდეოს ან Playlist-ის ბმული."
        )
        return

    if busy:
        return

    check_button.config(state="disabled")
    download_button.config(state="disabled")

    songs_list.delete(0, tk.END)

    status_label.config(
        text="ვკითხულობ Playlist-ს...",
        fg="blue"
    )

    progress.start(10)

    threading.Thread(
        target=read_playlist_worker,
        args=(link,),
        daemon=True
    ).start()


# ==========================================
# 4. ბმულის ჩასმა
# ==========================================

def paste_link():

    try:
        value = root.clipboard_get()
        link_entry.delete(0, tk.END)
        link_entry.insert(0, value)

    except tk.TclError:
        messagebox.showwarning(
            "ყურადღება",
            "ჯერ დააკოპირე YouTube ბმული."
        )


# ==========================================
# 5. ჩამოტვირთვის პროგრესი
# ==========================================

def download_progress(data):

    if data["status"] == "downloading":

        filename = Path(
            data.get("filename", "")
        ).name

        percent = data.get("_percent_str", "").strip()

        events.put(
            ("progress", f"{filename} — {percent}")
        )

    elif data["status"] == "finished":

        events.put(
            ("progress", "აუდიო ჩამოიტვირთა, მიმდინარეობს MP3 გარდაქმნა...")
        )


# ==========================================
# 6. YouTube აუდიოს MP3-ად მიღება
# ==========================================

def download_worker(link):

    try:

        before = set(OUTPUT_FOLDER.glob("*.mp3"))

        options = {
            "format": "bestaudio/best",
            "outtmpl": str(
                OUTPUT_FOLDER / "%(title).150B [%(id)s].%(ext)s"
            ),

            "ffmpeg_location": FFMPEG_PATH,

            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192"
                }
            ],

            "progress_hooks": [download_progress],

            "ignoreerrors": True,
            "noplaylist": False,
            "playlistend": 100,

            "quiet": True,
            "no_warnings": True,

            "windowsfilenames": True,
            "overwrites": False,
            "continuedl": True
        }

        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([link])

        after = set(OUTPUT_FOLDER.glob("*.mp3"))

        new_files = len(after - before)

        events.put(
            ("finished", new_files)
        )

    except Exception as error:

        events.put(
            ("error", str(error))
        )


# ==========================================
# 7. ჩამოტვირთვის დაწყება
# ==========================================

def start_download():

    global busy

    link = link_entry.get().strip()

    if not valid_link(link):
        messagebox.showwarning(
            "ყურადღება",
            "ჯერ შეიყვანე სწორი YouTube ბმული."
        )
        return

    if busy:
        return

    if not songs_list.size():
        messagebox.showwarning(
            "ყურადღება",
            "ჯერ დააჭირე CHECK LINK-ს."
        )
        return

    answer = messagebox.askyesno(
        "დადასტურება",
        "დაიწყოს Playlist-ის აუდიოს ჩამოტვირთვა და MP3-ად გარდაქმნა?"
    )

    if not answer:
        return

    busy = True

    check_button.config(state="disabled")
    download_button.config(state="disabled")

    status_label.config(
        text="მიმდინარეობს ჩამოტვირთვა და გარდაქმნა...",
        fg="blue"
    )

    progress.stop()
    progress["value"] = 0
    progress["mode"] = "indeterminate"
    progress.start(12)

    threading.Thread(
        target=download_worker,
        args=(link,),
        daemon=True
    ).start()


# ==========================================
# 8. შედეგების მიღება
# ==========================================

def process_events():

    global busy

    try:

        while True:

            event = events.get_nowait()
            kind = event[0]

            if kind == "playlist":

                progress.stop()
                progress["value"] = 0
                progress["mode"] = "determinate"

                songs = event[1]

                songs_list.delete(0, tk.END)

                for index, title in enumerate(songs, 1):
                    songs_list.insert(
                        tk.END,
                        f"{index}. {title}"
                    )

                status_label.config(
                    text=f"მოიძებნა {len(songs)} ჩანაწერი",
                    fg="green"
                )

                check_button.config(state="normal")
                download_button.config(
                    state="normal" if songs else "disabled"
                )

            elif kind == "progress":

                status_label.config(text=event[1])

            elif kind == "finished":

                busy = False

                progress.stop()
                progress["mode"] = "determinate"

                check_button.config(state="normal")
                download_button.config(state="normal")

                count = event[1]

                status_label.config(
                    text=f"დასრულებულია! შეიქმნა {count} ახალი MP3 ფაილი.",
                    fg="green"
                )

                messagebox.showinfo(
                    "დასრულებულია",
                    f"ახალი MP3 ფაილები: {count}\n\n"
                    f"შენახვის ადგილი:\n{OUTPUT_FOLDER}\n\n"
                    "შეამოწმე საქაღალდე."
                )

            elif kind == "error":

                busy = False

                progress.stop()
                progress["mode"] = "determinate"

                check_button.config(state="normal")
                download_button.config(state="normal")

                status_label.config(
                    text="დაფიქსირდა შეცდომა",
                    fg="red"
                )

                messagebox.showerror(
                    "შეცდომა",
                    event[1][:1500]
                )

    except queue.Empty:
        pass

    root.after(200, process_events)


# ==========================================
# 9. მთავარი ფანჯარა
# ==========================================

root = tk.Tk()

root.title(APP_TITLE)
root.geometry("850x700")
root.minsize(700, 600)


# სათაური

tk.Label(
    root,
    text="YOUTUBE MUSIC CONVERTER",
    font=("Arial", 23, "bold")
).pack(pady=20)


# ბმულის ტექსტი

tk.Label(
    root,
    text="ჩასვი YouTube ვიდეოს ან Playlist-ის ბმული:",
    font=("Arial", 11)
).pack(pady=5)


# ბმულის ველი

link_entry = tk.Entry(
    root,
    width=90,
    font=("Arial", 10)
)

link_entry.pack(pady=10, ipady=7)


# PASTE

tk.Button(
    root,
    text="PASTE LINK",
    width=22,
    command=paste_link
).pack(pady=5)


# CHECK

check_button = tk.Button(
    root,
    text="CHECK LINK",
    width=22,
    command=check_link
)

check_button.pack(pady=5)


# სტატუსი

status_label = tk.Label(
    root,
    text="მზადაა სამუშაოდ",
    font=("Arial", 10),
    fg="blue"
)

status_label.pack(pady=12)


# სიმღერების სია

tk.Label(
    root,
    text="აღმოჩენილი სიმღერები:",
    font=("Arial", 11, "bold")
).pack(pady=5)

list_frame = tk.Frame(root)
list_frame.pack(
    fill="both",
    expand=True,
    padx=25,
    pady=5
)

scrollbar = tk.Scrollbar(list_frame)
scrollbar.pack(side="right", fill="y")

songs_list = tk.Listbox(
    list_frame,
    font=("Arial", 10),
    yscrollcommand=scrollbar.set
)

songs_list.pack(
    side="left",
    fill="both",
    expand=True
)

scrollbar.config(command=songs_list.yview)


# პროგრესი

progress = ttk.Progressbar(
    root,
    length=500,
    mode="determinate"
)

progress.pack(pady=12)


# DOWNLOAD

download_button = tk.Button(
    root,
    text="DOWNLOAD ALL & CONVERT TO MP3",
    font=("Arial", 12, "bold"),
    bg="#218838",
    fg="white",
    width=36,
    command=start_download,
    state="disabled"
)

download_button.pack(pady=12)


# შენახვის მისამართი

tk.Label(
    root,
    text=f"შენახვის ადგილი: {OUTPUT_FOLDER}",
    font=("Arial", 9),
    fg="blue"
).pack(pady=10)


# გაშვება

print("YouTube Music Converter მზადაა.")
print("FFmpeg:", FFMPEG_PATH)
print("შენახვა:", OUTPUT_FOLDER)

root.after(200, process_events)

root.mainloop()
