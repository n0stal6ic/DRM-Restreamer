import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
import subprocess
import threading
import os
import json
import shutil
import http.server
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

class _HLSHandler(http.server.SimpleHTTPRequestHandler):
    serve_dir: str = ""

    def translate_path(self, path):
        path = path.split("?", 1)[0].split("#", 1)[0].lstrip("/")
        return os.path.join(self.serve_dir, path)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass

def _make_handler(serve_dir: str):
    class Handler(_HLSHandler):
        pass
    Handler.serve_dir = serve_dir
    return Handler

class _EntryPicker(tk.Toplevel):
    def __init__(self, parent, entries):
        super().__init__(parent)
        self.title("Select Stream Entry")
        self.resizable(True, False)
        self.grab_set()
        self.result = None

        self.configure(bg="#1e1e1e")

        tk.Label(self, text="Multiple entries found — choose one:",
                 bg="#1e1e1e", fg="#cccccc",
                 font=("Segoe UI", 9)).pack(padx=12, pady=(10, 4), anchor="w")

        frame = tk.Frame(self, bg="#1e1e1e")
        frame.pack(fill="both", expand=True, padx=12, pady=(0, 6))

        sb = tk.Scrollbar(frame)
        sb.pack(side="right", fill="y")

        self._lb = tk.Listbox(frame, yscrollcommand=sb.set,
                              bg="#2a2a2a", fg="#cccccc",
                              selectbackground="#3a5a8a", selectforeground="#ffffff",
                              font=("Consolas", 9), relief="flat",
                              activestyle="none", width=60,
                              height=min(len(entries), 12))
        self._lb.pack(side="left", fill="both", expand=True)
        sb.config(command=self._lb.yview)

        for e in entries:
            title = e.get("title") or e.get("url") or "(untitled)"
            mtype = ", ".join(m.get("type", "?") for m in e.get("manifests", []))
            self._lb.insert(tk.END, f"  {title}  [{mtype}]")

        self._lb.selection_set(0)
        self._lb.bind("<Double-Button-1>", lambda _: self._ok())

        row = tk.Frame(self, bg="#1e1e1e")
        row.pack(fill="x", padx=12, pady=(0, 10))
        tk.Button(row, text="Select", command=self._ok,
                  bg="#2a2a2a", fg="#cccccc", relief="flat",
                  padx=12, pady=4).pack(side="right")
        tk.Button(row, text="Cancel", command=self.destroy,
                  bg="#2a2a2a", fg="#cccccc", relief="flat",
                  padx=10, pady=4).pack(side="right", padx=(0, 4))

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_x(), parent.winfo_y()
        w, h   = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 2}")

    def _ok(self):
        sel = self._lb.curselection()
        if sel:
            self.result = sel[0]
        self.destroy()

class _StreamPicker(tk.Toplevel):

    def __init__(self, parent, streams: list):
        super().__init__(parent)
        self.title("Stream Picker")
        self.resizable(True, True)
        self.grab_set()
        self.result = None

        BG   = "#1e1e1e"
        SURF = "#2a2a2a"
        FG   = "#cccccc"
        DIM  = "#888888"

        self.configure(bg=BG)

        self._vid_streams = [s for s in streams if s["type"] == "video"]
        self._aud_streams = [s for s in streams if s["type"] == "audio"]
        self._sub_streams = [s for s in streams if s["type"] == "subtitle"]

        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=12, pady=10)

        def make_section(parent_frame, title, stream_list, multi):
            tk.Label(parent_frame, text=title, bg=BG, fg=FG,
                     font=("Segoe UI", 9)).pack(anchor="w", pady=(8, 2))
            row = tk.Frame(parent_frame, bg=BG)
            row.pack(fill="both", expand=bool(multi))

            sb = tk.Scrollbar(row)
            sb.pack(side="right", fill="y")

            lb = tk.Listbox(
                row,
                yscrollcommand=sb.set,
                bg=SURF, fg=FG,
                selectbackground="#3a5a8a", selectforeground="#ffffff",
                font=("Consolas", 9), relief="flat",
                activestyle="none", width=58,
                height=min(max(len(stream_list), 1), 6),
                selectmode=tk.EXTENDED if multi else tk.SINGLE,
            )
            lb.pack(side="left", fill="both", expand=True)
            sb.config(command=lb.yview)

            if not stream_list:
                lb.insert(tk.END, "  (none)")
                lb.configure(state="disabled")
            else:
                for s in stream_list:
                    lb.insert(tk.END, "  " + s["label"])

            return lb

        self._vid_lb = make_section(outer, "Video  (select one)",
                                    self._vid_streams, multi=False)
        self._aud_lb = make_section(outer, "Audio  (select one or more)",
                                    self._aud_streams, multi=True)
        self._sub_lb = make_section(outer, "Subtitle  (select any, or none)",
                                    self._sub_streams, multi=True)

        if self._vid_streams:
            self._vid_lb.selection_set(0)
        if self._aud_streams:
            self._aud_lb.selection_set(0)

        btns = tk.Frame(self, bg=BG)
        btns.pack(fill="x", padx=12, pady=(2, 10))
        tk.Button(btns, text="Apply", command=self._ok,
                  bg=SURF, fg=FG, relief="flat",
                  padx=12, pady=4).pack(side="right")
        tk.Button(btns, text="Cancel", command=self.destroy,
                  bg=SURF, fg=FG, relief="flat",
                  padx=10, pady=4).pack(side="right", padx=(0, 4))

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_x(), parent.winfo_y()
        w, h   = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 2}")

    def _ok(self):
        def ids(lb, lst):
            return [lst[i]["id"] for i in lb.curselection()]

        self.result = {
            "video":    ids(self._vid_lb, self._vid_streams),
            "audio":    ids(self._aud_lb, self._aud_streams),
            "subtitle": ids(self._sub_lb, self._sub_streams),
        }
        self.destroy()

class RestreamerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("HLS / DASH Restreamer")
        self.resizable(True, True)
        self.minsize(680, 580)
        self.configure(bg="#1e1e1e")

        self._proc_nm3      = None
        self._proc_ffmpeg   = None
        self._server        = None
        self._server_thread = None
        self._output_dir    = None
        self._running       = False
        self._log_lock      = threading.Lock()
        self._stream_selection = None

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        BG   = "#1e1e1e"
        SURF = "#2a2a2a"
        FG   = "#cccccc"
        DIM  = "#888888"

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TLabel",            background=BG,   foreground=FG,   font=("Segoe UI", 9))
        style.configure("Dim.TLabel",        background=BG,   foreground=DIM,  font=("Segoe UI", 8))
        style.configure("TFrame",            background=BG)
        style.configure("TLabelframe",       background=BG,   foreground=FG,   bordercolor="#444444")
        style.configure("TLabelframe.Label", background=BG,   foreground=FG,   font=("Segoe UI", 9))
        style.configure("TEntry",            fieldbackground=SURF, foreground=FG,
                        insertcolor=FG, bordercolor="#444444", relief="flat")
        style.configure("TCheckbutton",      background=BG,   foreground=FG,   font=("Segoe UI", 9))
        style.map("TCheckbutton",            background=[("active", BG)])
        style.configure("TCombobox",         fieldbackground=SURF, foreground=FG,
                        selectbackground=SURF, selectforeground=FG)
        style.map("TCombobox",               fieldbackground=[("readonly", SURF)])
        style.configure("TButton",           background=SURF, foreground=FG,
                        font=("Segoe UI", 9), relief="flat", padding=(8, 3))
        style.map("TButton",                 background=[("active", "#383838")])

        pad = dict(padx=10, pady=4)

        def lf(text):
            return ttk.LabelFrame(self, text=text, padding=8)

        def lbl(parent, text, dim=False, **kw):
            return ttk.Label(parent, text=text,
                             style="Dim.TLabel" if dim else "TLabel", **kw)

        def entry(parent, var, **kw):
            return ttk.Entry(parent, textvariable=var, **kw)

        def btn(parent, text, cmd):
            return ttk.Button(parent, text=text, command=cmd)

        def cb(parent, var, vals, **kw):
            return ttk.Combobox(parent, textvariable=var,
                                values=vals, state="readonly", **kw)

        pf = lf("Tool Paths")
        pf.pack(fill="x", **pad)

        for r, (label, attr, default) in enumerate([
            ("N_m3u8DL-RE.exe", "_nm3_path",    "N_m3u8DL-RE.exe"),
            ("ffmpeg.exe",      "_ffmpeg_path",  "ffmpeg.exe"),
        ]):
            lbl(pf, label).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 6))
            var = tk.StringVar(value=default)
            setattr(self, attr, var)
            entry(pf, var).grid(row=r, column=1, sticky="ew", pady=2)
            btn(pf, "Browse…", lambda v=var: self._browse_exec(v)).grid(
                row=r, column=2, padx=(4, 0))
        pf.columnconfigure(1, weight=1)

        sf = lf("Stream Source")
        sf.pack(fill="x", **pad)

        lbl(sf, "URL").grid(row=0, column=0, sticky="w", pady=2, padx=(0, 6))
        self._url = tk.StringVar()
        entry(sf, self._url).grid(row=0, column=1, sticky="ew", pady=2)
        btn(sf, "Import JSON", self._import_json).grid(row=0, column=2, padx=(4, 0))
        lbl(sf, "M3U8 / MPD", dim=True).grid(row=1, column=1, sticky="w")

        picker_row = ttk.Frame(sf)
        picker_row.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        btn(picker_row, "Parse Streams…", self._fetch_and_parse_streams_bg).pack(
            side="left")
        self._stream_status = tk.Label(
            picker_row, text="", bg=BG, fg=DIM,
            font=("Consolas", 8))
        self._stream_status.pack(side="left", padx=(8, 0))
        self._stream_clear_btn = ttk.Button(
            picker_row, text="Clear", command=self._clear_stream_selection)
        self._stream_clear_btn.pack(side="left", padx=(4, 0))
        self._stream_clear_btn.configure(state="disabled")

        lbl(sf, "Headers").grid(row=3, column=0, sticky="nw", pady=(8, 2), padx=(0, 6))
        self._headers = tk.Text(sf, height=3, bg=SURF, fg=FG,
                                insertbackground=FG, relief="flat",
                                font=("Consolas", 8), borderwidth=0)
        self._headers.grid(row=3, column=1, sticky="ew", pady=(8, 2))


        lbl(sf, "Keys").grid(row=5, column=0, sticky="nw", pady=(6, 2), padx=(0, 6))
        self._key = tk.Text(sf, height=2, bg=SURF, fg=FG,
                            insertbackground=FG, relief="flat",
                            font=("Consolas", 8), borderwidth=0)
        self._key.grid(row=5, column=1, sticky="ew", pady=(6, 2))


        sf.columnconfigure(1, weight=1)

        of = lf("Options")
        of.pack(fill="x", **pad)

        self._is_live = tk.BooleanVar(value=True)
        ttk.Checkbutton(of, text="Live stream", variable=self._is_live).grid(
            row=0, column=0, sticky="w")

        lbl(of, "Port").grid(row=0, column=1, sticky="e", padx=(14, 4))
        self._port = tk.IntVar(value=8888)
        entry(of, self._port, width=7).grid(row=0, column=2, sticky="w")

        lbl(of, "Seg. secs").grid(row=0, column=3, sticky="e", padx=(14, 4))
        self._seg_time = tk.IntVar(value=4)
        entry(of, self._seg_time, width=5).grid(row=0, column=4, sticky="w")

        lbl(of, "Quality").grid(row=0, column=5, sticky="e", padx=(14, 4))
        self._quality = tk.StringVar(value="Auto (best)")
        cb(of, self._quality,
           ["Auto (best)", "1080p", "720p", "480p", "360p"],
           width=10).grid(row=0, column=6, sticky="w")

        lbl(of, "Stream title").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self._stream_title = tk.StringVar()
        entry(of, self._stream_title).grid(
            row=1, column=1, columnspan=4, sticky="ew", pady=(6, 0))

        lbl(of, "Extra args").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self._extra_args = tk.StringVar()
        entry(of, self._extra_args).grid(
            row=2, column=1, columnspan=6, sticky="ew", pady=(6, 0))

        of.columnconfigure(6, weight=1)

        ef = lf("Encoding")
        ef.pack(fill="x", **pad)

        lbl(ef, "Video").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self._v_codec = tk.StringVar(value="Copy")
        v_cb = cb(ef, self._v_codec,
                  ["Copy", "H.264 (libx264)", "H.265 (libx265)"], width=16)
        v_cb.grid(row=0, column=1, sticky="w")
        v_cb.bind("<<ComboboxSelected>>", self._on_codec_change)

        lbl(ef, "Bitrate").grid(row=0, column=2, sticky="e", padx=(14, 4))
        self._v_bitrate = tk.StringVar(value="")
        self._v_bitrate_entry = entry(ef, self._v_bitrate, width=8)
        self._v_bitrate_entry.grid(row=0, column=3, sticky="w")

        lbl(ef, "Audio").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(6, 0))
        self._a_codec = tk.StringVar(value="Copy")
        a_cb = cb(ef, self._a_codec,
                  ["Copy", "AAC", "MP3 (libmp3lame)", "AC3"], width=16)
        a_cb.grid(row=1, column=1, sticky="w", pady=(6, 0))
        a_cb.bind("<<ComboboxSelected>>", self._on_codec_change)

        lbl(ef, "Bitrate").grid(row=1, column=2, sticky="e", padx=(14, 4), pady=(6, 0))
        self._a_bitrate = tk.StringVar(value="")
        self._a_bitrate_entry = entry(ef, self._a_bitrate, width=8)
        self._a_bitrate_entry.grid(row=1, column=3, sticky="w", pady=(6, 0))

        self._save_mkv = tk.BooleanVar(value=False)
        ttk.Checkbutton(ef, text="Archive to MKV",
                        variable=self._save_mkv,
                        command=self._on_mkv_toggle).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self._mkv_path = tk.StringVar()
        self._mkv_path_entry = entry(ef, self._mkv_path)
        self._mkv_path_entry.grid(row=2, column=2, columnspan=2, sticky="ew",
                                  pady=(8, 0), padx=(4, 0))
        self._mkv_browse_btn = btn(ef, "Browse…", self._browse_mkv)
        self._mkv_browse_btn.grid(row=2, column=4, sticky="w",
                                  pady=(8, 0), padx=(4, 0))

        self._on_codec_change()
        self._on_mkv_toggle()

        cf = ttk.Frame(self)
        cf.pack(fill="x", padx=10, pady=4)

        self._start_btn = btn(cf, "Start", self._start)
        self._start_btn.pack(side="left")

        self._stop_btn = btn(cf, "Stop", self._stop)
        self._stop_btn.configure(state="disabled")
        self._stop_btn.pack(side="left", padx=(4, 0))

        self._url_label = tk.Label(cf, text="", bg=BG, fg="#6a9fd8",
                                   font=("Consolas", 9))
        self._url_label.pack(side="left", padx=(12, 0))

        btn(cf, "Copy URL", self._copy_url).pack(side="left", padx=(4, 0))

        lf2 = lf("Log")
        lf2.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        self._log = scrolledtext.ScrolledText(
            lf2, height=10, bg="#141414", fg="#a8c8a8",
            font=("Consolas", 8), state="disabled", relief="flat",
        )
        self._log.pack(fill="both", expand=True)

        btn(lf2, "Clear", self._clear_log).pack(anchor="e", pady=(3, 0))

    def _on_codec_change(self, _event=None):
        v_copy = self._v_codec.get() == "Copy"
        a_copy = self._a_codec.get() == "Copy"
        self._v_bitrate_entry.configure(state="disabled" if v_copy else "normal")
        self._a_bitrate_entry.configure(state="disabled" if a_copy else "normal")

    def _on_mkv_toggle(self):
        enabled = self._save_mkv.get()
        self._mkv_path_entry.configure(state="normal" if enabled else "disabled")
        self._mkv_browse_btn.configure(state="normal" if enabled else "disabled")

    def _build_codec_args(self) -> str:
        v = self._v_codec.get()
        a = self._a_codec.get()
        vbr = self._v_bitrate.get().strip()
        abr = self._a_bitrate.get().strip()

        parts: list = []

        if v == "Copy":
            parts.append("-c:v copy")
        elif v.startswith("H.264"):
            parts.append("-c:v libx264")
            parts.append(f"-b:v {vbr}" if vbr else "-crf 23")
        elif v.startswith("H.265"):
            parts.append("-c:v libx265")
            parts.append(f"-b:v {vbr}" if vbr else "-crf 28")

        if a == "Copy":
            parts.append("-c:a copy")
        elif a == "AAC":
            parts.append(f"-c:a aac{' -b:a ' + abr if abr else ''}")
        elif a.startswith("MP3"):
            parts.append(f"-c:a libmp3lame{' -b:a ' + abr if abr else ''}")
        elif a == "AC3":
            parts.append(f"-c:a ac3{' -b:a ' + abr if abr else ''}")

        return " ".join(parts)

    @staticmethod
    def _parse_mpd_streams(content: bytes) -> list:
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            raise ValueError(f"XML parse error: {exc}") from exc

        ns = ""
        if root.tag.startswith("{"):
            ns = root.tag.split("}")[0] + "}"

        streams = []

        for period in root.findall(f"{ns}Period"):
            for adapt in period.findall(f"{ns}AdaptationSet"):
                adapt_ct   = adapt.get("contentType", "")
                adapt_mime = adapt.get("mimeType", "")
                adapt_lang = adapt.get("lang", "")
                adapt_lbl  = adapt.get("label", "")
                adapt_codec = adapt.get("codecs", "")

                for rep in adapt.findall(f"{ns}Representation"):
                    rep_id  = rep.get("id", "?")
                    codec   = rep.get("codecs", adapt_codec)
                    bw      = int(rep.get("bandwidth", 0))
                    mime    = rep.get("mimeType", adapt_mime).lower()
                    ct      = adapt_ct.lower()
                    width   = int(rep.get("width",  adapt.get("width",  0) or 0))
                    height  = int(rep.get("height", adapt.get("height", 0) or 0))
                    sr      = rep.get("audioSamplingRate",
                                      adapt.get("audioSamplingRate", ""))

                    if "video" in mime or "video" in ct:
                        stype = "video"
                    elif "audio" in mime or "audio" in ct:
                        stype = "audio"
                    elif "text" in mime or "text" in ct or "subtitle" in ct:
                        stype = "subtitle"
                    else:
                        cl = codec.lower()
                        if any(x in cl for x in ("avc", "hvc", "hevc", "vp9", "av01", "dvh")):
                            stype = "video"
                        elif any(x in cl for x in ("mp4a", "opus", "ac-3", "ec-3", "flac")):
                            stype = "audio"
                        else:
                            stype = "unknown"

                    parts = [f"id={rep_id}"]
                    if stype == "video" and width and height:
                        parts.append(f"{width}\u00d7{height}")
                    if stype == "audio" and adapt_lang:
                        parts.append(adapt_lang.upper())
                    if adapt_lbl:
                        parts.append(adapt_lbl)
                    base_codec = codec.split(".")[0] if codec else ""
                    if base_codec:
                        parts.append(base_codec)
                    if bw:
                        if bw >= 1_000_000:
                            parts.append(f"{bw / 1_000_000:.1f} Mbps")
                        else:
                            parts.append(f"{bw // 1000} kbps")
                    if sr and stype == "audio":
                        parts.append(f"{sr} Hz")

                    streams.append({
                        "id":        rep_id,
                        "type":      stype,
                        "codec":     codec,
                        "width":     width,
                        "height":    height,
                        "bandwidth": bw,
                        "lang":      adapt_lang,
                        "label":     "  ".join(parts),
                    })

        return streams

    def _fetch_and_parse_streams_bg(self):
        url = self._url.get().strip()
        if not url:
            messagebox.showerror("No URL", "Enter an MPD URL first.")
            return
        self._stream_status.configure(text="fetching…", fg="#888888")
        threading.Thread(target=self._fetch_and_parse_streams,
                         args=(url,), daemon=True).start()

    def _fetch_and_parse_streams(self, url: str):
        try:
            req = urllib.request.Request(url)
            req.add_header("User-Agent", "Mozilla/5.0")
            for line in self._headers.get("1.0", tk.END).strip().splitlines():
                line = line.strip()
                if ":" in line:
                    name, _, value = line.partition(":")
                    req.add_header(name.strip(), value.strip())

            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read()

            streams = self._parse_mpd_streams(content)

            if not streams:
                self.after(0, lambda: messagebox.showinfo(
                    "No streams", "No streams found in the MPD."))
                self.after(0, lambda: self._stream_status.configure(text=""))
                return

            self.after(0, lambda: self._show_stream_picker(streams))

        except Exception as exc:
            msg = str(exc)
            self.after(0, lambda: messagebox.showerror("Fetch error", msg))
            self.after(0, lambda: self._stream_status.configure(text="error"))

    def _show_stream_picker(self, streams: list):
        self._stream_status.configure(text="")
        dlg = _StreamPicker(self, streams)
        self.wait_window(dlg)
        if dlg.result is None:
            return

        sel = dlg.result
        if not any(sel.values()):
            self._stream_selection = None
            self._stream_status.configure(text="auto", fg="#888888")
            self._stream_clear_btn.configure(state="disabled")
            return

        self._stream_selection = sel

        parts = []
        if sel.get("video"):
            parts.append("V:" + ",".join(sel["video"]))
        if sel.get("audio"):
            parts.append("A:" + ",".join(sel["audio"]))
        if sel.get("subtitle"):
            parts.append("S:" + ",".join(sel["subtitle"]))
        self._stream_status.configure(
            text="  ".join(parts) if parts else "auto", fg="#6a9fd8")
        self._stream_clear_btn.configure(state="normal")

    def _clear_stream_selection(self):
        self._stream_selection = None
        self._stream_status.configure(text="", fg="#888888")
        self._stream_clear_btn.configure(state="disabled")

    def _import_json(self):
        path = filedialog.askopenfilename(
            title="Import logs.json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("JSON parse error", str(e))
            return

        if not isinstance(data, list):
            data = [data]
        if not data:
            messagebox.showinfo("Empty", "No entries found.")
            return

        if len(data) == 1:
            entry = data[0]
        else:
            dlg = _EntryPicker(self, data)
            self.wait_window(dlg)
            if dlg.result is None:
                return
            entry = data[dlg.result]

        chosen_urls = {m.get("url") for m in entry.get("manifests", []) if m.get("url")}
        merged_keys = list(entry.get("keys", []))
        seen_kids   = {k.get("kid") for k in merged_keys}

        for other in data:
            if other is entry:
                continue
            other_urls = {m.get("url") for m in other.get("manifests", []) if m.get("url")}
            if chosen_urls & other_urls:
                for k in other.get("keys", []):
                    if k.get("kid") not in seen_kids:
                        merged_keys.append(k)
                        seen_kids.add(k.get("kid"))

        added = len(merged_keys) - len(entry.get("keys", []))
        if added:
            self._log_msg(f"[import] Merged {added} extra key(s) from same-URL entries.\n")

        self._apply_entry(dict(entry, keys=merged_keys))

    def _apply_entry(self, entry: dict):
        manifests = entry.get("manifests", [])
        manifest  = (next((m for m in manifests if m.get("type", "").upper() == "DASH"), None)
                     or (manifests[0] if manifests else None))

        if manifest:
            self._url.set(manifest.get("url", ""))
            headers = manifest.get("headers", {})
            self._headers.delete("1.0", tk.END)
            if isinstance(headers, dict):
                self._headers.insert("1.0", "\n".join(f"{k}: {v}" for k, v in headers.items()))
            elif isinstance(headers, str):
                self._headers.insert("1.0", headers)

        keys = entry.get("keys", [])
        if keys:
            lines = []
            for k in keys:
                kid, key = k.get("kid", ""), k.get("k", "")
                lines.append(f"{kid}:{key}" if kid and key else key)
            self._key.delete("1.0", tk.END)
            self._key.insert("1.0", "\n".join(lines))

        if not self._stream_title.get():
            title = entry.get("title", "")
            if title:
                self._stream_title.set(title)

        title = entry.get("title") or entry.get("url", "(unknown)")
        n = len(keys)
        self._log_msg(f"[import] {title}  ({n} key{'s' if n != 1 else ''})\n")

    def _browse_exec(self, var: tk.StringVar):
        path = filedialog.askopenfilename(title="Select executable",
                                          filetypes=[("Executables", "*.exe"), ("All", "*.*")])
        if path:
            var.set(path)

    def _browse_mkv(self):
        path = filedialog.asksaveasfilename(
            title="Save MKV archive",
            defaultextension=".mkv",
            filetypes=[("Matroska", "*.mkv"), ("All files", "*.*")],
        )
        if path:
            self._mkv_path.set(path)

    def _copy_url(self):
        url = self._url_label.cget("text")
        if url:
            self.clipboard_clear()
            self.clipboard_append(url)
            self._log_msg("[info] URL copied.\n")

    def _clear_log(self):
        self._log.configure(state="normal")
        self._log.delete("1.0", tk.END)
        self._log.configure(state="disabled")

    def _log_msg(self, text: str):
        def _do():
            with self._log_lock:
                self._log.configure(state="normal")
                self._log.insert(tk.END, text)
                self._log.see(tk.END)
                self._log.configure(state="disabled")
        self.after(0, _do)

    def _set_controls(self, running: bool):
        self._running = running
        self._start_btn.configure(state="disabled" if running else "normal")
        self._stop_btn.configure(state="normal"   if running else "disabled")
        if not running:
            self.after(0, lambda: self._url_label.configure(text=""))

    def _start(self):
        url = self._url.get().strip()
        if not url:
            messagebox.showerror("Missing URL", "Enter a stream URL first.")
            return

        nm3  = self._nm3_path.get().strip()
        ff   = self._ffmpeg_path.get().strip()
        port = self._port.get()

        if not shutil.which(nm3) and not os.path.isfile(nm3):
            messagebox.showerror("N_m3u8DL-RE.exe not found",
                                 f"Cannot find N_m3u8DL-RE.exe at: {nm3}")
            return
        if not shutil.which(ff) and not os.path.isfile(ff):
            messagebox.showerror("ffmpeg.exe not found",
                                 f"Cannot find ffmpeg.exe at: {ff}")
            return

        script_dir = os.path.dirname(os.path.abspath(__file__))
        self._output_dir = os.path.join(script_dir, "hls_output")
        shutil.rmtree(self._output_dir, ignore_errors=True)
        os.makedirs(self._output_dir, exist_ok=True)
        self._log_msg(f"[info] Output: {self._output_dir}\n")
        self._set_controls(True)
        threading.Thread(target=self._run_pipeline,
                         args=(url, nm3, ff, port), daemon=True).start()

    def _stop(self):
        self._log_msg("[info] Stopping...\n")
        self._kill_procs()
        self._stop_server()
        if self._output_dir and os.path.isdir(self._output_dir):
            for f in os.listdir(self._output_dir):
                fp = os.path.join(self._output_dir, f)
                try:
                    if os.path.isfile(fp):
                        os.remove(fp)
                except OSError:
                    pass
            self._output_dir = None
        self._set_controls(False)
        self._log_msg("[info] Stopped.\n")

    def _on_close(self):
        self._stop()
        self.destroy()

    def _run_pipeline(self, url: str, nm3_exe: str, ff_exe: str, port: int):
        try:
            live = self._is_live.get()

            nm3_abs = shutil.which(nm3_exe) or os.path.abspath(nm3_exe)
            nm3_dir = os.path.dirname(nm3_abs)
            ff_abs  = shutil.which(ff_exe) or os.path.abspath(ff_exe)
            mp4d    = os.path.join(nm3_dir, "mp4decrypt.exe")

            hls_manifest = os.path.join(self._output_dir, "stream.m3u8")
            seg_pattern  = os.path.join(self._output_dir, "seg%06d.ts")

            nm3_cmd = [
                nm3_exe, url,
                "--ffmpeg-binary-path", ff_abs,
                "--tmp-dir",  self._output_dir,
                "--save-dir", self._output_dir,
            ]

            if os.path.isfile(mp4d):
                nm3_cmd += ["--decryption-binary-path", mp4d]

            if live:
                nm3_cmd += ["--live-real-time-merge", "--live-pipe-mux"]

            sel = self._stream_selection
            if sel:
                nm3_cmd += ["--auto-select"]
                if sel.get("video"):
                    nm3_cmd += ["-sv", f"id={sel['video'][0]}"]
                if sel.get("audio"):
                    if len(sel["audio"]) == 1:
                        nm3_cmd += ["-sa", f"id={sel['audio'][0]}"]
                    else:
                        nm3_cmd += ["-sa",
                                    " OR ".join(f"id={a}" for a in sel["audio"])]
                if sel.get("subtitle"):
                    if len(sel["subtitle"]) == 1:
                        nm3_cmd += ["-ss", f"id={sel['subtitle'][0]}"]
                    else:
                        nm3_cmd += ["-ss",
                                    " OR ".join(f"id={s}" for s in sel["subtitle"])]
                self._log_msg(f"[info] Stream selection: {sel}\n")
            else:
                quality = self._quality.get()
                if quality == "Auto (best)":
                    nm3_cmd += ["--auto-select"]
                else:
                    res = quality.replace("p", "")
                    nm3_cmd += ["--auto-select",
                                "-sv", f"res={res}", "-sa", "best", "-ds", "all"]

            for line in self._headers.get("1.0", tk.END).strip().splitlines():
                line = line.strip()
                if line:
                    nm3_cmd += ["--header", line]

            for line in self._key.get("1.0", tk.END).strip().splitlines():
                line = line.strip()
                if line:
                    nm3_cmd += ["--key", line]

            extra = self._extra_args.get().strip()
            if extra:
                nm3_cmd += extra.split()

            codec_args = self._build_codec_args()
            title_str  = self._stream_title.get().strip()
            title_arg  = (f' -metadata title="{title_str.replace(chr(34), "")}"'
                          if title_str else "")

            env = os.environ.copy()

            if live:
                pipe_opts = (
                    f"{codec_args}{title_arg}"
                    f" -f hls"
                    f" -hls_time {self._seg_time.get()}"
                    f" -hls_list_size 10"
                    f" -hls_flags delete_segments+append_list+omit_endlist"
                    f' -hls_segment_filename "{seg_pattern}"'
                    f' "{hls_manifest}"'
                )

                if self._save_mkv.get():
                    mkv_path = self._mkv_path.get().strip()
                    if not mkv_path:
                        script_dir = os.path.dirname(os.path.abspath(__file__))
                        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                        mkv_path = os.path.join(script_dir, f"archive_{ts}.mkv")
                        self.after(0, lambda p=mkv_path: self._mkv_path.set(p))
                    pipe_opts += f' -c copy "{mkv_path}"'
                    self._log_msg(f"[info] Archiving to: {mkv_path}\n")

                env["RE_LIVE_PIPE_OPTIONS"] = pipe_opts
                self._log_msg(f"[env] RE_LIVE_PIPE_OPTIONS={pipe_opts}\n")

            self._log_msg(f"[nm3] {' '.join(nm3_cmd)}\n\n")

            self._start_server(self._output_dir, port)
            restream_url = f"http://localhost:{port}/stream.m3u8"
            self.after(0, lambda: self._url_label.configure(text=restream_url))
            self._log_msg(f"[http] {restream_url}\n\n")

            if not live:
                ff_cmd = (
                    [ff_exe, "-loglevel", "warning",
                     "-analyzeduration", "20000000", "-probesize", "20000000",
                     "-i", "pipe:0"]
                    + codec_args.split()
                    + (["-metadata", f"title={title_str}"] if title_str else [])
                    + ["-f", "hls",
                       "-hls_time",             str(self._seg_time.get()),
                       "-hls_list_size",        "10",
                       "-hls_flags",            "delete_segments+append_list+omit_endlist",
                       "-hls_segment_filename", seg_pattern,
                       hls_manifest]
                )
                self._log_msg(f"[ff]  {' '.join(ff_cmd)}\n\n")
                self._proc_ffmpeg = subprocess.Popen(
                    ff_cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                )

            self._proc_nm3 = subprocess.Popen(
                nm3_cmd,
                env=env,
                cwd=self._output_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )

            threading.Thread(target=self._drain_stream,
                             args=(self._proc_nm3.stdout, "[nm3] "),
                             daemon=True).start()

            if live:
                self._proc_nm3.wait()
                self._log_msg(
                    f"\n[info] N_m3u8DL-RE.exe exited (code {self._proc_nm3.returncode}).\n")
            else:
                if self._proc_ffmpeg:
                    for line in self._proc_ffmpeg.stdout:
                        self._log_msg(line.decode(errors="replace"))
                    self._proc_ffmpeg.wait()
                    self._log_msg(
                        f"\n[info] ffmpeg.exe exited (code {self._proc_ffmpeg.returncode}).\n")

        except Exception as e:
            self._log_msg(f"\n[error] {e}\n")
        finally:
            if self._running:
                self.after(0, self._stop)

    def _drain_stream(self, stream, prefix: str):
        for line in stream:
            self._log_msg(prefix + line.decode(errors="replace"))

    def _start_server(self, serve_dir: str, port: int):
        handler = _make_handler(serve_dir)
        self._server = http.server.HTTPServer(("", port), handler)
        self._server_thread = threading.Thread(
            target=self._server.serve_forever, daemon=True)
        self._server_thread.start()
        self._log_msg(f"[http] Server on :{port}\n")

    def _stop_server(self):
        if self._server:
            self._server.shutdown()
            self._server = None
            self._log_msg("[http] Server stopped.\n")

    def _kill_procs(self):
        for proc in (self._proc_ffmpeg, self._proc_nm3):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._proc_nm3    = None
        self._proc_ffmpeg = None

if __name__ == "__main__":
    app = RestreamerApp()
    app.mainloop()