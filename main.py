from tkinter import *
from tkinter import ttk, messagebox
from datetime import datetime
from collections import deque as dq
import time, csv, os, random, math, sys

import matplotlib
matplotlib.use('TkAgg')
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

Log_file = 'Vital_signs.csv'

# vital sign class
class Vital_stimulator():
    def __init__(self, mode='Normal'):
        self.t = 0.0
        self.dt = 0.5  # step in time (seconds)
        self.set_mode(mode)
        # setting internal drift as 0
        self.hr_drift = 0.0
        self.spo2_drift = 0.0
        self.bp_drift = 0.0
        self.temp_drift = 0.0

    def set_mode(self, mode="Normal"):
        # store current mode for logging
        self.mode = mode
        if mode == "Normal":
            self.hr_base = 78
            self.spo2_base = 97
            self.temp_base = 36.9
            self.bp_sys_base = 118
            self.bp_dia_base = 76
        elif mode == "Fever":
            self.hr_base = 95
            self.spo2_base = 96
            self.temp_base = 38.5
            self.bp_sys_base = 120
            self.bp_dia_base = 78
        elif mode == "Hypoxia":
            self.hr_base = 92
            self.spo2_base = 88
            self.temp_base = 36.8
            self.bp_sys_base = 115
            self.bp_dia_base = 74
        else:
            self.hr_base = 78
            self.spo2_base = 92
            self.temp_base = 36.9
            self.bp_sys_base = 118
            self.bp_dia_base = 76

    def step(self):
        self.t += self.dt
        s1 = math.sin(2 * math.pi * (self.t / 10.0))
        s2 = math.sin(2 * math.pi * (self.t / 60.0))

        # random walks for drift
        self.hr_drift += random.uniform(-0.2, 0.2)
        self.spo2_drift += random.uniform(-0.05, 0.05)
        self.bp_drift += random.uniform(-0.5, 0.5)
        self.temp_drift += random.uniform(-0.03, 0.03)

        # make signals with a bit noise
        hr = self.hr_base + self.hr_drift + 4 * s1 + 2 * s2 + random.uniform(-1.0, 1.0)
        spo2 = self.spo2_base + self.spo2_drift + 0.3 * s1 + 0.3 * s2 + random.uniform(-0.5, 0.5)
        temp = self.temp_base + self.temp_drift + 0.2 * s2 + random.uniform(-0.05, 0.05)
        bp_sys = self.bp_sys_base + self.bp_drift + 4 * s1 + random.uniform(-2.0, 2.0)
        bp_dia = self.bp_dia_base + self.bp_drift / 2.0 + 2 * s1 + random.uniform(-1.5, 1.5)

        # clamp to sensible ranges
        hr = max(30, min(180, hr))
        spo2 = max(70, min(100, spo2))
        temp = max(34.0, min(41.0, temp))
        bp_sys = max(80, min(220, bp_sys))
        bp_dia = max(40, min(140, bp_dia))

        return {
            "hr": int(round(hr)),
            "spo2": int(round(spo2)),
            "temp": round(temp, 1),
            "sys": int(round(bp_sys)),
            "dia": int(round(bp_dia)),
            "t": self.t
        }


# GUI App
class vitalapp():
    def __init__(self, root):
        self.root = root
        root.title("Vital Sign Monitoring Simulator")
        root.geometry("860x380")

        # simulator
        self.sim = Vital_stimulator("Normal")
        self.running = False
        # after() expects milliseconds
        self.update_interval = int(self.sim.dt * 1000)  # 500 ms
        self.last_alarm_time = 0.0
        self.alarm_interval = 2.5  # seconds

        # buffers
        self.maxlen = 240
        self.tbuf = dq(maxlen=self.maxlen)
        self.hrbuf = dq(maxlen=self.maxlen)
        self.spo2buf = dq(maxlen=self.maxlen)

        # controls frame
        control = ttk.Frame(root, padding=8)
        control.pack(side=TOP, fill=X)

        ttk.Label(control, text='mode').pack(side='left')
        self.mode_var = StringVar(value="Normal")
        self.mode_box = ttk.Combobox(control, textvariable=self.mode_var,
                                     values=["Normal", "Fever", "Hypoxia"], width=10, state="readonly")
        self.mode_box.pack(side='left', padx=6)
        self.mode_box.bind("<<ComboboxSelected>>", self.on_mode_change)

        self.button_start = Button(control, text="Start", command=self.start, state=NORMAL)
        self.button_pause = Button(control, text="Pause", command=self.pause, state=DISABLED)
        self.button_stop = Button(control, text="Stop", command=self.reset, state=DISABLED)
        self.button_start.pack(side='left', padx=6)
        self.button_pause.pack(side='left', padx=6)
        self.button_stop.pack(side='left', padx=6)

        self.log_var = BooleanVar(value=True)
        self.chk_log = ttk.Checkbutton(control, text='Log to CSV', variable=self.log_var)
        self.chk_log.pack(side=LEFT, padx=15)

        # readout labels
        readout = ttk.Frame(root, padding=8)
        readout.pack(side=TOP, fill=X)

        big_font = ("Times New Roman", 12, "bold")
        self.lbl_hr = ttk.Label(readout, text="HR: -- bpm", font=big_font)
        self.lbl_spo2 = ttk.Label(readout, text="Spo2: -- %", font=big_font)
        self.lbl_temp = ttk.Label(readout, text="Temperature: -- °C", font=big_font)
        self.lbl_bp = ttk.Label(readout, text="BP: --/-- mmHg", font=big_font)

        self.lbl_hr.pack(side=LEFT, padx=14)
        self.lbl_spo2.pack(side=LEFT, padx=14)
        self.lbl_temp.pack(side=LEFT, padx=14)
        self.lbl_bp.pack(side=LEFT, padx=14)

        # plotting area
        plots = ttk.Frame(root, padding=8)
        plots.pack(side=TOP, fill=BOTH, expand=TRUE)

        self.fig = Figure(figsize=(8.6, 3.8), dpi=100)
        self.x_hr = self.fig.add_subplot(2, 1, 1)
        self.x_spo2 = self.fig.add_subplot(2, 1, 2)

        # HR subplot
        self.x_hr.set_title("Heart Rate (bpm)")
        self.x_hr.set_ylim(40, 160)
        self.x_hr.set_xlim(0, self.maxlen)
        self.hr_line, = self.x_hr.plot([], [], lw=1.8)
        self.x_hr.axhline(60, ls="--")
        self.x_hr.axhline(100, ls="--")
        self.x_hr.set_ylabel('bpm')

        # SpO2 subplot
        self.x_spo2.set_title("SpO2 (%)")
        self.x_spo2.set_ylim(80, 100)
        self.x_spo2.set_xlim(0, self.maxlen)
        self.sp_line, = self.x_spo2.plot([], [], lw=1.8)
        self.x_spo2.axhline(92, ls="--")
        self.x_spo2.set_ylabel('%')
        self.x_spo2.set_xlabel('Last N samples')

        self.canvas = FigureCanvasTkAgg(self.fig, master=plots)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=BOTH, expand=TRUE)

        self._ensure_log_header()
        self._display_values(dict(hr=0, sys=0, dia=0, spo2=0, temp=0.0, t=0.0))

    # controls
    def on_mode_change(self, evt=None):
        self.sim.set_mode(self.mode_var.get())

    def start(self):
        if not self.running:
            self.running = True
            self.button_start.config(state=DISABLED)
            self.button_pause.config(state=NORMAL)
            self.button_stop.config(state=NORMAL)
            # schedule first tick
            self._tick()

    def pause(self):
        if self.running:
            self.running = False
            self.button_start.config(state=NORMAL)
            self.button_pause.config(state=DISABLED)

    def reset(self):
        # stop and clear buffers
        self.running = False
        self.button_start.config(state=NORMAL)
        self.button_pause.config(state=DISABLED)
        self.button_stop.config(state=DISABLED)
        self.tbuf.clear()
        self.hrbuf.clear()
        self.spo2buf.clear()
        self._display_values(dict(hr=0, sys=0, dia=0, spo2=0, temp=0.0, t=0.0))
        self._redraw()

    def _tick(self):
        if not self.running:
            return
        sample = self.sim.step()
        self._handle_alerts(sample)
        self._append_buffers(sample)
        self._display_values(sample)
        self._redraw()
        if self.log_var.get():
            self._log(sample)
        # schedule next tick (milliseconds)
        self.root.after(self.update_interval, self._tick)

    def _append_buffers(self, s1):
        self.tbuf.append(s1['t'])
        self.hrbuf.append(s1['hr'])
        self.spo2buf.append(s1['spo2'])

    def _display_values(self, s1):
        self.lbl_hr.config(text=f"HR: {s1['hr']} bpm")
        self.lbl_bp.config(text=f"BP: {s1['sys']}/{s1['dia']} mmHg")
        self.lbl_spo2.config(text=f"Spo2: {s1['spo2']} %")
        self.lbl_temp.config(text=f"Temperature: {s1['temp']} °C")

    def _redraw(self):
        x = list(range(len(self.hrbuf)))
        self.hr_line.set_data(x, list(self.hrbuf))
        self.sp_line.set_data(x, list(self.spo2buf))

        # update x-limits so the plot scrolls as data comes in
        n = max(1, len(self.hrbuf))
        visible = max(self.maxlen, n)
        self.x_hr.set_xlim(0, visible)
        self.x_spo2.set_xlim(0, visible)

        self.canvas.draw_idle()

    def _handle_alerts(self, s1):
        hr_alert = (s1['hr'] < 60) or (s1['hr'] > 100)
        spo2_alert = (s1['spo2'] < 92)
        temp_alert = (s1['temp'] < 36.0) or (s1['temp'] > 38.0)
        bp_alert = (s1['sys'] > 140) or (s1['dia'] > 90)

        self._set_label_color(self.lbl_hr, "red" if hr_alert else "green")
        self._set_label_color(self.lbl_spo2, "red" if spo2_alert else "green")
        self._set_label_color(self.lbl_temp, "red" if temp_alert else "green")
        self._set_label_color(self.lbl_bp, "red" if bp_alert else "green")

        if (hr_alert or bp_alert or spo2_alert or temp_alert):
            now = time.time()
            if now - self.last_alarm_time > self.alarm_interval:
                try:
                    self.root.bell()
                except Exception:
                    pass
                finally:
                    # always update last alarm timestamp
                    self.last_alarm_time = now

    def _set_label_color(self, ttk_label, color):
        try:
            ttk_label.configure(foreground=color)
        except Exception:
            pass

    def _ensure_log_header(self):
        if not os.path.exists(Log_file) or os.stat(Log_file).st_size == 0:
            with open(Log_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["timestamp", "mode", "t_sec", "hr", "spo2", "temp_c", "bp_sys", "bp_dia"])

    def _log(self, s1):
        with open(Log_file, "a", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                datetime.now().isoformat(timespec="seconds"),
                getattr(self.sim, "mode", "Unknown"),
                round(s1['t'], 1),
                s1['hr'],
                s1['spo2'],
                s1['temp'],
                s1['sys'],
                s1['dia']
            ])


def main():
    root = Tk()
    app = vitalapp(root)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        messagebox.showerror("Fatal Error", str(e))
        raise


