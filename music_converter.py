
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from urllib.parse import urlparse, parse_qs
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
checking = False

checked_link = None
request_version = 0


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
# 3. YouTube ბმულის ნორმალიზაცია
# ==========================================

def normalize_youtube_link(link):

    parsed = urlparse(link.strip())
    params = parse_qs(parsed.query)

    video_id = params.get("v", [None])[0]
    playlist_id = params.get("list", [""])[0]

    # Radio Mix (RD...) უნდა გადაიქცეს
    # კონკრეტული ვიდეოს ბმულად.

    if video_id and playlist_id.startswith("RD"):

        return f"https://www.youtube.com/watch?v={video_id}"

    return link.strip()


# ==========================================
# 4. ძველი სიმღერების გასუფთავება
# ==========================================

def clear_old_songs():

    global checked_link

    checked_link = None

    songs_list.delete(0, tk.END)

    download_button.config(state="disabled")

    status_label.config(
        text="ახალი ბმული ჩასმულია. შეამოწმე CHECK LINK-ით.",
        fg="blue"
    )


def on_link_changed(*args):

    global request_version
    global checking

    request_version += 1

    clear_old_songs()

    # თუ ძველი ბმულის შემოწმება ჯერ კიდევ მიმდინარეობს,
    # ძველი შედეგი აღარ უნდა მივიღოთ.

    if checking:

        checking = False

        progress.stop()
        progress["mode"] = "determinate"

        check_button.config(state="normal")


# ==========================================
# 5. Playlist-ის ან ვიდეოს წაკითხვა
# ==========================================

def read_playlist_worker(link, version):

    try:

        normalized_link = normalize_youtube_link(link)

        options = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "skip_download": True,
            "ignoreerrors": True,
            "playlistend": 100
        }

        with yt_dlp.YoutubeDL(options) as ydl:

            info = ydl.extract_info(
                normalized_link,
                download=False
            )

        if not info:
            raise Exception("YouTube ბმული ვერ მოიძებნა.")

        entries = info.get("entries")

        # თუ ჩვეულებრივი ვიდეოა,
        # მხოლოდ ერთი სიმღერა გამოჩნდება.

        if entries is None:

            songs = [
                info.get("title", "უცნობი სათაური")
            ]

        else:

            songs = [
                item.get("title", "უცნობი სათაური")
                for item in entries
                if item
            ]

        events.put(
            ("playlist", version, link, songs)
        )

    except Exception as error:

        events.put(
            ("error", version, link, str(error))
        )


# ==========================================
# 6. ბმულის შემოწმება
# ==========================================

def check_link():

    global checking

    link = link_var.get().strip()

    if not valid_link(link):

        messagebox.showwarning(
            "ბმულის შეცდომა",
            "ჩასვი სწორი YouTube ვიდეოს ან Playlist-ის ბმული."
        )

        return

    if busy or checking:
        return

    clear_old_songs()

    checking = True

    current_version = request_version

    check_button.config(state="disabled")
    download_button.config(state="disabled")

    status_label.config(
        text="ვკითხულობ YouTube ბმულს...",
        fg="blue"
    )

    progress.stop()
    progress["value"] = 0
    progress["mode"] = "indeterminate"
    progress.start(10)

    threading.Thread(
        target=read_playlist_worker,
        args=(link, current_version),
        daemon=True
    ).start()


# ==========================================
# 7. ბმულის ჩასმა
# ==========================================

def paste_link():

    try:

        value = root.clipboard_get()

        link_var.set(value)

        link_entry.icursor(tk.END)

    except tk.TclError:

        messagebox.showwarning(
            "ყურადღება",
            "ჯერ დააკოპირე YouTube ბმული."
        )


# ==========================================
# 8. ჩამოტვირთვის პროგრესი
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
            (
                "progress",
                "აუდიო ჩამოიტვირთა, მიმდინარეობს MP3 გარდაქმნა..."
            )
        )


# ==========================================
# 9. YouTube აუდიოს MP3-ად მიღება
# ==========================================

def download_worker(link):

    try:

        before = set(OUTPUT_FOLDER.glob("*.mp3"))

        normalized_link = normalize_youtube_link(link)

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

            "ignoreerrors": False,

            "noplaylist": True if (
                normalized_link != link
            ) else False,

            "playlistend": 100,

            "quiet": True,
            "no_warnings": True,

            "windowsfilenames": True,
            "overwrites": False,
            "continuedl": True
        }

        with yt_dlp.YoutubeDL(options) as ydl:

            ydl.download([normalized_link])

        after = set(OUTPUT_FOLDER.glob("*.mp3"))

        new_files = len(after - before)

        events.put(
            ("finished", new_files)
        )

    except Exception as error:

        events.put(
            ("download_error", str(error))
        )


# ==========================================
# 10. ჩამოტვირთვის დაწყება
# ==========================================

def start_download():

    global busy

    link = link_var.get().strip()

    if not valid_link(link):

        messagebox.showwarning(
            "ყურადღება",
            "ჯერ შეიყვანე სწორი YouTube ბმული."
        )

        return

    if busy or checking:
        return

    if not checked_link or checked_link != link:

        messagebox.showwarning(
            "ყურადღება",
            "ჯერ დააჭირე CHECK LINK-ს და შეამოწმე ახალი ბმული."
        )

        return

    if not songs_list.size():

        messagebox.showwarning(
            "ყურადღება",
            "ამ ბმულზე სიმღერები არ მოიძებნა."
        )

        return

    answer = messagebox.askyesno(
        "დადასტურება",
        "დაიწყოს ამ ბმულის აუდიოს ჩამოტვირთვა "
        "და MP3-ად გარდაქმნა?"
    )

    if not answer:
        return

    busy = True

    check_button.config(state="disabled")
    download_button.config(state="disabled")

    link_entry.config(state="disabled")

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
        args=(checked_link,),
        daemon=True
    ).start()


# ==========================================
# 11. შედეგების მიღება
# ==========================================

def process_events():

    global busy
    global checking
    global checked_link

    try:

        while True:

            event = events.get_nowait()
            kind = event[0]

            # ----------------------------------
            # Playlist / ვიდეოს შედეგი
            # ----------------------------------

            if kind == "playlist":

                version = event[1]
                link = event[2]
                songs = event[3]

                # ძველი მოთხოვნის შედეგის უგულებელყოფა

                if version != request_version:
                    continue

                if link != link_var.get().strip():
                    continue

                checking = False

                progress.stop()
                progress["value"] = 0
                progress["mode"] = "determinate"

                songs_list.delete(0, tk.END)

                for index, title in enumerate(songs, 1):

                    songs_list.insert(
                        tk.END,
                        f"{index}. {title}"
                    )

                checked_link = link if songs else None

                status_label.config(
                    text=f"მოიძებნა {len(songs)} სიმღერა",
                    fg="green" if songs else "red"
                )

                check_button.config(state="normal")

                download_button.config(
                    state="normal" if songs else "disabled"
                )

            # ----------------------------------
            # ჩამოტვირთვის პროგრესი
            # ----------------------------------

            elif kind == "progress":

                status_label.config(
                    text=event[1]
                )

            # ----------------------------------
            # ჩამოტვირთვა დასრულდა
            # ----------------------------------

            elif kind == "finished":

                busy = False

                progress.stop()
                progress["mode"] = "determinate"

                link_entry.config(state="normal")
                check_button.config(state="normal")

                download_button.config(
                    state="normal"
                    if checked_link == link_var.get().strip()
                    and songs_list.size()
                    else "disabled"
                )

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

            # ----------------------------------
            # შეცდომა Playlist-ის შემოწმებისას
            # ----------------------------------

            elif kind == "error":

                version = event[1]
                link = event[2]
                error_message = event[3]

                if version != request_version:
                    continue

                if link != link_var.get().strip():
                    continue

                checking = False
                checked_link = None

                progress.stop()
                progress["mode"] = "determinate"

                check_button.config(state="normal")
                download_button.config(state="disabled")

                status_label.config(
                    text="დაფიქსირდა შეცდომა",
                    fg="red"
                )

                messagebox.showerror(
                    "შეცდომა",
                    error_message[:1500]
                )

            # ----------------------------------
            # შეცდომა ჩამოტვირთვისას
            # ----------------------------------

            elif kind == "download_error":

                busy = False

                progress.stop()
                progress["mode"] = "determinate"

                link_entry.config(state="normal")
                check_button.config(state="normal")

                download_button.config(
                    state="normal"
                    if checked_link == link_var.get().strip()
                    and songs_list.size()
                    else "disabled"
                )

                status_label.config(
                    text="ჩამოტვირთვისას დაფიქსირდა შეცდომა",
                    fg="red"
                )

                messagebox.showerror(
                    "ჩამოტვირთვის შეცდომა",
                    event[1][:1500]
                )

    except queue.Empty:
        pass

    root.after(200, process_events)


# ==========================================
# 12. მთავარი ფანჯარა
# ==========================================

root = tk.Tk()

root.title(APP_TITLE)
root.geometry("850x700")
root.minsize(700, 600)


# ბმულის ცვლადი

link_var = tk.StringVar()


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
    textvariable=link_var,
    width=90,
    font=("Arial", 10)
)

link_entry.pack(pady=10, ipady=7)


# ბმულის ცვლილების მონიტორინგი

link_var.trace_add(
    "write",
    on_link_changed
)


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

scrollbar.config(
    command=songs_list.yview
)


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


# ==========================================
# 13. პროგრამის გაშვება
# ==========================================

print("YouTube Music Converter მზადაა.")
print("FFmpeg:", FFMPEG_PATH)
print("შენახვა:", OUTPUT_FOLDER)

root.after(200, process_events)

root.mainloop()
