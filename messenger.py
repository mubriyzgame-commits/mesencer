"""Mesencer - Cloudflare Worker serverinə qoşulan masaüstü proqram.
İşə salmaq: python messenger.py    (lazım: pip install websocket-client)
"""
import json
import math
import queue
import random
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import websocket  # pip install websocket-client

# ====== BURANI BİR DƏFƏ DƏYİŞ: Cloudflare Worker ünvanın (wrangler deploy-dan sonra) ======
SERVER_URL = "wss://mesencer.mubriyzgame.workers.dev"
# ========================================================================================

BG = "#10131c"
PANEL = "#191f2d"
PANEL2 = "#20283a"
FG = "#edf1fa"
MUTED = "#8994aa"
ACCENT = "#7c6cff"
GREEN = "#35c98a"
FONT = ("Segoe UI", 10)


class Bug:
    """Mesaj gələndə ekranın üstündən keçən balaca böcək (hər pəncərənin üstündə görünür)."""
    W, H = 46, 30
    KEY = "#010203"  # bu rəng şəffaf olur

    def __init__(self, root, on_done):
        self.on_done = on_done
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.sw = sw
        self.dir = random.choice((1, -1))
        self.x = -self.W if self.dir == 1 else sw
        self.base_y = random.randint(int(sh * 0.12), int(sh * 0.85))
        self.frame = 0

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)           # çərçivəsiz, tapşırıq çubuğunda yox
        self.win.attributes("-topmost", True)     # hər şeyin üstündə
        try:
            self.win.attributes("-transparentcolor", self.KEY)
        except tk.TclError:
            pass
        self.win.configure(bg=self.KEY)
        self.cv = tk.Canvas(self.win, width=self.W, height=self.H, bg=self.KEY,
                            highlightthickness=0)
        self.cv.pack()
        self.win.geometry(f"{self.W}x{self.H}+{self.x}+{self.base_y}")
        self.win.update_idletasks()
        self.click_through()
        self.step()

    def click_through(self):
        """Klik böcəyin içindən keçir, fokusu da oğurlamır."""
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            style = u.GetWindowLongW(hwnd, -20)
            # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
            u.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x80 | 0x08000000)
        except Exception:
            pass

    def draw(self):
        c, d, f = self.cv, self.dir, self.frame
        c.delete("all")
        cx, cy = self.W // 2, self.H // 2
        # ayaqlar (növbə ilə tərpənir)
        for i in range(3):
            lx = cx + d * (i * 7 - 7)
            sw = 4 if (f // 2 + i) % 2 else -4
            c.create_line(lx, cy + 4, lx + sw, cy + 12, fill="#111", width=2)
            c.create_line(lx, cy - 4, lx + sw, cy - 12, fill="#111", width=2)
        # qırmızı bədən, qara xallar, qara baş
        c.create_oval(cx - d * 3 - 13, cy - 9, cx - d * 3 + 13, cy + 9,
                      fill="#d62828", outline="#111", width=1)
        c.create_line(cx - d * 3, cy - 9, cx - d * 3, cy + 9, fill="#111", width=1)
        for dx, dy in ((-6, -3), (-6, 4), (4, -4), (4, 3)):
            px, py = cx - d * 3 + dx, cy + dy
            c.create_oval(px - 2, py - 2, px + 2, py + 2, fill="#111", outline="#111")
        hx = cx + d * 13
        c.create_oval(hx - 5, cy - 5, hx + 5, cy + 5, fill="#111", outline="#111")
        c.create_line(hx + d * 3, cy - 3, hx + d * 9, cy - 8, fill="#111", width=1)  # bığlar
        c.create_line(hx + d * 3, cy + 3, hx + d * 9, cy + 8, fill="#111", width=1)

    def step(self):
        self.frame += 1
        self.x += self.dir * 5
        y = self.base_y + int(4 * math.sin(self.frame / 5))
        self.draw()
        self.win.geometry(f"+{self.x}+{y}")
        if self.x < -self.W - 5 or self.x > self.sw + 5:
            self.win.destroy()
            self.on_done(self)
        else:
            self.win.after(25, self.step)


class App:
    def __init__(self, root):
        self.root = root
        self.ws = None
        self.connected = False
        self.send_lock = threading.Lock()
        self.my_name = ""
        self.my_group = "A"
        self.bugs = []
        self.q = queue.Queue()
        root.title("Mesencer")
        root.configure(bg=BG)
        root.geometry("420x440")
        root.minsize(380, 400)
        self.login_screen()
        self.setup_boss_key()
        self.root.after(100, self.poll)
        self.root.protocol("WM_DELETE_WINDOW", self.close_app)

    # ---------- Boss mod: tək Alt basanda gizlən / geri qayıt ----------
    def setup_boss_key(self):
        try:
            import ctypes
            get_key = ctypes.windll.user32.GetAsyncKeyState  # yalnız Windows
        except (ImportError, AttributeError, OSError):
            self.root.bind("<KeyRelease-Alt_L>", lambda e: self.root.iconify())
            return

        VK_ALT = 0x12
        # Alt-dan başqa bütün düymələr (Alt+Tab, Alt+F4, AltGr və s. sayılmasın)
        others = [k for k in range(0x08, 0xFF) if k not in (VK_ALT, 0xA4, 0xA5)]
        state = {"down": False, "other": False}

        def tick():
            alt = bool(get_key(VK_ALT) & 0x8000)
            if alt:
                if not state["down"]:
                    state["down"], state["other"] = True, False
                elif not state["other"] and any(get_key(k) & 0x8000 for k in others):
                    state["other"] = True
            elif state["down"]:
                state["down"] = False
                if not state["other"]:
                    self.toggle_boss()
            self.root.after(30, tick)

        tick()

    def spawn_bug(self):
        if len(self.bugs) >= 4:  # eyni anda çox böcək olmasın
            return
        self.bugs.append(Bug(self.root, lambda b: self.bugs.remove(b)))

    def toggle_boss(self):
        if self.root.state() in ("withdrawn", "iconic"):
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        else:
            self.root.withdraw()

    # ---------- Giriş ekranı ----------
    def login_screen(self):
        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(fill="both", expand=True)
        card = tk.Frame(self.frame, bg=PANEL, padx=34, pady=30,
                        highlightthickness=1, highlightbackground="#2b3448")
        card.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(card, text="M", bg=ACCENT, fg="white",
                 font=("Segoe UI", 18, "bold"), width=3).pack(pady=(0, 14))
        tk.Label(card, text="Mesencer", font=("Segoe UI", 25, "bold"),
                 bg=PANEL, fg=FG).pack()
        tk.Label(card, text="Öz qrupuna qoşul və söhbətə başla",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).pack(pady=(5, 24))
        tk.Label(card, text="ADIN", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 7))
        self.name_var = tk.StringVar()
        self.name_entry = tk.Entry(card, textvariable=self.name_var,
                                   font=("Segoe UI", 12), bg=PANEL2, fg=FG,
                                   insertbackground=FG, relief="flat", width=29,
                                   highlightthickness=1, highlightbackground="#303b52",
                                   highlightcolor=ACCENT)
        self.name_entry.pack(ipady=11, padx=1)
        self.name_entry.focus()
        tk.Label(card, text="QRUP", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(18, 7))
        self.group_var = tk.StringVar(value="A")
        self.group_box = ttk.Combobox(card, textvariable=self.group_var,
                                      values=("A", "B"), state="readonly",
                                      width=27, justify="center", font=("Segoe UI", 11))
        self.group_box.pack(ipady=7)
        self.join_btn = tk.Button(card, text="Qoşul  →", command=self.connect,
                                  bg=ACCENT, activebackground="#6959e8",
                                  fg="white", activeforeground="white",
                                  font=("Segoe UI", 11, "bold"), relief="flat",
                                  padx=20, pady=11, cursor="hand2")
        self.join_btn.pack(fill="x", pady=(24, 0))
        tk.Label(card, text="Ayrı qruplar • Özəl söhbət otaqları",
                 bg=PANEL, fg="#69758d", font=("Segoe UI", 8)).pack(pady=(17, 0))
        self.root.bind("<Return>", lambda e: self.connect())

    def connect(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showwarning("Diqqət", "Adını yaz.")
            return
        if "SENIN-ADIN" in SERVER_URL:
            messagebox.showerror("Xəta", "messenger.py faylında SERVER_URL-i öz Cloudflare "
                                         "ünvanınla dəyiş.")
            return
        group = self.group_var.get()
        self.join_btn.config(state="disabled", text="Qoşulur...")
        self.root.update_idletasks()
        try:
            # A və B qrupları serverdə ayrı otaqlardır.
            room_url = SERVER_URL.rstrip("/") + "/" + group.lower()
            self.ws = websocket.create_connection(room_url, timeout=10)
            self.ws.settimeout(None)
            self.ws.send(json.dumps({"name": name}, ensure_ascii=False))
            reply = json.loads(self.ws.recv())
        except Exception:
            try:
                if self.ws:
                    self.ws.close()
            except Exception:
                pass
            self.ws = None
            self.join_btn.config(state="normal", text="Qoşul  →")
            messagebox.showerror("Xəta", "Serverə qoşulmaq olmadı. İnternetini yoxla və bir də cəhd et.")
            return
        if reply.get("type") != "ok":
            self.join_btn.config(state="normal", text="Qoşul")
            messagebox.showerror("Xəta", reply.get("text", "Qoşulmaq olmadı."))
            try:
                self.ws.close()
            except Exception:
                pass
            return
        self.connected = True
        self.my_name = name
        self.my_group = group
        self.root.title("Mesencer — Qrup " + group)
        self.frame.destroy()
        self.root.unbind("<Return>")
        self.chat_screen()
        threading.Thread(target=self.listen, daemon=True).start()
        self.keepalive()

    # ---------- Çat ekranı ----------
    def chat_screen(self):
        self.root.geometry("900x600")
        self.root.minsize(680, 420)
        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Sol panel
        side = tk.Frame(self.frame, bg=PANEL, width=185)
        side.pack(side="left", fill="y", padx=(0, 10))
        side.pack_propagate(False)

        brand = tk.Frame(side, bg=PANEL)
        brand.pack(fill="x", padx=14, pady=(16, 20))
        tk.Label(brand, text="M", bg=ACCENT, fg="white",
                 font=("Segoe UI", 12, "bold"), width=2, pady=4).pack(side="left")
        tk.Label(brand, text="  Mesencer", bg=PANEL, fg=FG,
                 font=("Segoe UI", 13, "bold")).pack(side="left")

        tk.Label(side, text="SÖHBƏT OTAĞI", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=15)
        room = tk.Frame(side, bg=PANEL2, padx=10, pady=10)
        room.pack(fill="x", padx=10, pady=(7, 18))
        tk.Label(room, text="●", bg=PANEL2, fg=GREEN).pack(side="left")
        tk.Label(room, text="  Qrup " + self.my_group, bg=PANEL2, fg=FG,
                 font=("Segoe UI", 10, "bold")).pack(side="left")

        tk.Label(side, text="İŞTİRAKÇILAR", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=15, pady=(0, 7))
        self.users_box = tk.Listbox(side, bg=PANEL, fg=FG, font=FONT,
                                    relief="flat", highlightthickness=0,
                                    selectbackground=PANEL2, activestyle="none")
        self.users_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        tk.Label(side, text="Mesencer • v2", bg=PANEL, fg="#65718a",
                 font=("Segoe UI", 8)).pack(anchor="w", padx=14, pady=(0, 12))

        # Sağ tərəf: grid composer-i həmişə aşağıda saxlayır
        main = tk.Frame(self.frame, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        header = tk.Frame(main, bg=PANEL, padx=14, pady=10)
        header.grid(row=0, column=0, sticky="ew")
        title_area = tk.Frame(header, bg=PANEL)
        title_area.pack(side="left")
        tk.Label(title_area, text="Ümumi söhbət", bg=PANEL, fg=FG,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(title_area, text="Qrup " + self.my_group + " • Mesajlar",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=(2, 0))
        self.status_label = tk.Label(header, text="● ONLAYN", bg=PANEL, fg=GREEN,
                                      font=("Segoe UI", 8, "bold"))
        self.status_label.pack(side="right")

        self.text = tk.Text(main, bg=BG, fg=FG, font=FONT, relief="flat",
                            state="disabled", wrap="word", padx=14, pady=10,
                            borderwidth=0, insertbackground=FG)
        self.text.grid(row=1, column=0, sticky="nsew", pady=8)
        self.text.tag_config("name", foreground="#a99cff", font=("Segoe UI", 10, "bold"))
        self.text.tag_config("time", foreground="#69758d", font=("Segoe UI", 8))
        self.text.tag_config("system", foreground=MUTED, font=("Segoe UI", 9, "italic"))

        composer = tk.Frame(main, bg=PANEL, padx=9, pady=8)
        composer.grid(row=2, column=0, sticky="ew")
        composer.grid_columnconfigure(0, weight=1)
        self.entry = tk.Entry(composer, font=("Segoe UI", 10), bg=PANEL2, fg=FG,
                              insertbackground=FG, relief="flat", bd=0)
        self.entry.grid(row=0, column=0, sticky="ew", ipady=8, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.send_message())
        self.entry.focus()
        self.send_btn = tk.Button(composer, text="Göndər  ➤", command=self.send_message,
                                  bg=ACCENT, activebackground="#6959e8", fg="white",
                                  activeforeground="white", font=("Segoe UI", 9, "bold"),
                                  relief="flat", padx=13, pady=7, cursor="hand2")
        self.send_btn.grid(row=0, column=1)

    def send_message(self):
        text = self.entry.get().strip()
        if text and self.connected:
            if self.send({"type": "msg", "text": text}):
                self.entry.delete(0, "end")

    # ---------- Şəbəkə ----------
    def send(self, obj):
        if not self.connected or not self.ws:
            return False
        try:
            with self.send_lock:
                self.ws.send(json.dumps(obj, ensure_ascii=False))
            return True
        except Exception:
            self.q.put({"type": "disconnected", "text": "Bağlantı kəsildi. Mesaj göndərilmədi."})
            return False

    def keepalive(self):
        """Hər 25 saniyədən bir 'ping' göndərir ki, bağlantı boş qalıb kəsilməsin."""
        if not self.connected or not self.ws:
            return
        try:
            with self.send_lock:
                self.ws.send("ping")
            self.root.after(25000, self.keepalive)
        except Exception:
            self.q.put({"type": "disconnected", "text": "Serverlə bağlantı kəsildi."})

    def listen(self):
        try:
            while True:
                data = self.ws.recv()
                if not data:
                    break
                try:
                    self.q.put(json.loads(data))
                except ValueError:
                    pass  # "pong"
        except Exception:
            pass
        self.q.put({"type": "disconnected", "text": "Serverlə bağlantı kəsildi."})

    def poll(self):
        while not self.q.empty():
            self.handle(self.q.get())
        self.root.after(100, self.poll)

    def close_app(self):
        self.connected = False
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass
        for bug in list(self.bugs):
            try:
                bug.win.destroy()
            except Exception:
                pass
        self.bugs.clear()
        self.root.destroy()

    def handle(self, m):
        t = m.get("type")
        if t == "users":
            self.users_box.delete(0, "end")
            for u in m["users"]:
                self.users_box.insert("end", "● " + u)
        elif t == "disconnected":
            if not self.connected:
                return
            self.connected = False
            try:
                if self.ws:
                    self.ws.close()
            except Exception:
                pass
            if hasattr(self, "status_label"):
                self.status_label.config(text="● OFFLAYN", fg="#e06c75")
            if hasattr(self, "send_btn"):
                self.send_btn.config(state="disabled")
            self.text.config(state="normal")
            self.text.insert("end", m.get("text", "Bağlantı kəsildi.") + "\n", "system")
            self.text.config(state="disabled")
            self.text.see("end")
        elif t in ("msg", "system"):
            if t == "msg" and m["name"] != self.my_name:
                self.spawn_bug()
            self.text.config(state="normal")
            if t == "msg":
                ts = m.get("ts")
                clock = time.strftime("%H:%M", time.localtime(ts / 1000)) if ts else ""
                self.text.insert("end", clock + "  ", "time")
                self.text.insert("end", m["name"] + ": ", "name")
                self.text.insert("end", m["text"] + "\n")
            else:
                self.text.insert("end", m["text"] + "\n", "system")
            self.text.config(state="disabled")
            self.text.see("end")


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
