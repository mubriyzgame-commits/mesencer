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

BG = "#1e1f26"
PANEL = "#272935"
FG = "#e8e8ef"
ACCENT = "#7c5cff"
FONT = ("Segoe UI", 11)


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
        self.my_name = ""
        self.my_group = "A"
        self.bugs = []
        self.q = queue.Queue()
        root.title("Mesencer")
        root.configure(bg=BG)
        root.geometry("380x285")
        self.login_screen()
        self.setup_boss_key()
        self.root.after(100, self.poll)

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
        self.frame.pack(expand=True)
        tk.Label(self.frame, text="Mesencer", font=("Segoe UI", 22, "bold"),
                 bg=BG, fg=ACCENT).pack(pady=(0, 15))
        self.name_var = tk.StringVar()
        self.name_entry = tk.Entry(self.frame, textvariable=self.name_var, font=("Segoe UI", 13),
                                   bg=PANEL, fg=FG, insertbackground=FG, relief="flat",
                                   width=20, justify="center")
        self.name_entry.pack(ipady=6)
        self.name_entry.focus()
        tk.Label(self.frame, text="Adını yaz", bg=BG, fg="#8a8a9a",
                 font=("Segoe UI", 9)).pack(pady=(4, 0))
        tk.Label(self.frame, text="Qrupunu seç", bg=BG, fg="#8a8a9a",
                 font=("Segoe UI", 9)).pack(pady=(10, 3))
        self.group_var = tk.StringVar(value="A")
        self.group_box = ttk.Combobox(self.frame, textvariable=self.group_var,
                                      values=("A", "B"), state="readonly",
                                      width=17, justify="center", font=("Segoe UI", 11))
        self.group_box.pack(ipady=3)
        self.join_btn = tk.Button(self.frame, text="Qoşul", command=self.connect, bg=ACCENT,
                                  fg="white", font=("Segoe UI", 11, "bold"), relief="flat",
                                  padx=24, pady=4)
        self.join_btn.pack(pady=15)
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
            self.join_btn.config(state="normal", text="Qoşul")
            messagebox.showerror("Xəta", "Serverə qoşulmaq olmadı. İnternetini yoxla.")
            return
        if reply.get("type") != "ok":
            self.join_btn.config(state="normal", text="Qoşul")
            messagebox.showerror("Xəta", reply.get("text", "Qoşulmaq olmadı."))
            try:
                self.ws.close()
            except Exception:
                pass
            return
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
        self.root.geometry("760x520")
        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(fill="both", expand=True, padx=8, pady=8)

        side = tk.Frame(self.frame, bg=PANEL, width=170)
        side.pack(side="right", fill="y", padx=(8, 0))
        side.pack_propagate(False)
        tk.Label(side, text="Qrup " + self.my_group + " — Onlayn", bg=PANEL, fg=ACCENT,
                 font=("Segoe UI", 11, "bold")).pack(pady=8)
        self.users_box = tk.Listbox(side, bg=PANEL, fg=FG, font=FONT, relief="flat",
                                    highlightthickness=0, selectbackground=PANEL)
        self.users_box.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        main = tk.Frame(self.frame, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        self.text = tk.Text(main, bg=PANEL, fg=FG, font=FONT, relief="flat",
                            state="disabled", wrap="word", padx=8, pady=8)
        self.text.pack(fill="both", expand=True)
        self.text.tag_config("name", foreground=ACCENT, font=("Segoe UI", 11, "bold"))
        self.text.tag_config("time", foreground="#8a8a9a", font=("Segoe UI", 9))
        self.text.tag_config("system", foreground="#8a8a9a", font=("Segoe UI", 10, "italic"))

        bottom = tk.Frame(main, bg=BG)
        bottom.pack(fill="x", pady=(8, 0))
        self.entry = tk.Entry(bottom, font=FONT, bg=PANEL, fg=FG,
                              insertbackground=FG, relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.entry.bind("<Return>", lambda e: self.send_message())
        self.entry.focus()
        tk.Button(bottom, text="Göndər", command=self.send_message, bg=ACCENT, fg="white",
                  font=("Segoe UI", 10, "bold"), relief="flat", padx=14).pack(
            side="left", padx=(8, 0), ipady=2)

    def send_message(self):
        text = self.entry.get().strip()
        if text:
            self.send({"type": "msg", "text": text})
            self.entry.delete(0, "end")

    # ---------- Şəbəkə ----------
    def send(self, obj):
        try:
            self.ws.send(json.dumps(obj, ensure_ascii=False))
        except Exception:
            self.q.put({"type": "system", "text": "Bağlantı kəsildi."})

    def keepalive(self):
        """Hər 25 saniyədən bir 'ping' göndərir ki, bağlantı boş qalıb kəsilməsin."""
        try:
            self.ws.send("ping")
            self.root.after(25000, self.keepalive)
        except Exception:
            pass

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
        self.q.put({"type": "system", "text": "Serverlə bağlantı kəsildi."})

    def poll(self):
        while not self.q.empty():
            self.handle(self.q.get())
        self.root.after(100, self.poll)

    def handle(self, m):
        t = m.get("type")
        if t == "users":
            self.users_box.delete(0, "end")
            for u in m["users"]:
                self.users_box.insert("end", "● " + u)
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
