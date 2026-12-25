using System;
using System.Drawing;
using System.Windows.Forms;

namespace Rawmote;

/// <summary>Says that the computer is about to go down, and lets whoever is sitting there object.</summary>
sealed class CountdownWindow : Form
{
    static readonly Color Ground = Color.FromArgb(0x16, 0x1E, 0x22), Ink = Color.FromArgb(0xE9, 0xEE, 0xF0),
        Quiet = Color.FromArgb(0x9A, 0xA8, 0xAF), Lamp = Color.FromArgb(0xF2, 0xB9, 0x2E);

    readonly DateTime end;
    readonly Label clock;
    readonly Timer timer = new() { Interval = 250 };

    public bool KeepOn { get; private set; }

    public CountdownWindow(string text, int seconds)
    {
        end = DateTime.UtcNow.AddSeconds(seconds);
        var scale = DeviceDpi / 96f;
        int Px(float size) => (int)Math.Round(size * scale);

        Text = "Rawmote";
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        TopMost = true;
        BackColor = Ground;
        ForeColor = Ink;
        Font = new Font("Segoe UI", 10.5f);
        Icon = Icon.ExtractAssociatedIcon(Sessions.Program_);

        var width = Px(400);
        var edge = Px(20);
        clock = new Label
        {
            Font = new Font("Segoe UI Semibold", 22f), AutoSize = true, Location = new Point(edge - Px(4), Px(12)), Text = Remaining(),
        };
        var message = new Label { Text = text, ForeColor = Quiet, AutoSize = true, MaximumSize = new Size(width - 2 * edge, 0), Location = new Point(edge, Px(60)) };
        Controls.Add(clock);
        Controls.Add(message);

        var top = message.Top + message.PreferredHeight + Px(18);
        var keep = Button("Keep it on", Lamp, Ground, new Rectangle(edge, top, Px(150), Px(40)));
        var fine = Button("OK", Color.FromArgb(0x26, 0x31, 0x37), Ink, new Rectangle(edge + Px(162), top, Px(90), Px(40)));
        keep.Click += (_, _) => { KeepOn = true; Close(); };
        fine.Click += (_, _) => Hide();
        ClientSize = new Size(width, top + Px(60));

        var area = Screen.PrimaryScreen.WorkingArea;
        Location = new Point(area.Right - Width - Px(16), area.Bottom - Height - Px(16));

        timer.Tick += (_, _) =>
        {
            clock.Text = Remaining();
            if (DateTime.UtcNow >= end) Close();
        };
        timer.Start();
    }

    // Appearing must not steal the keyboard from whatever is being typed.
    protected override bool ShowWithoutActivation => true;

    public void CloseFromOutside()
    {
        try { BeginInvoke(new Action(Close)); }
        catch (InvalidOperationException) { }
    }

    string Remaining()
    {
        var left = TimeSpan.FromSeconds(Math.Max(0, Math.Ceiling((end - DateTime.UtcNow).TotalSeconds)));
        return $"{(int)left.TotalMinutes}:{left.Seconds:00}";
    }

    Button Button(string text, Color ground, Color ink, Rectangle place)
    {
        var button = new Button
        {
            Text = text, BackColor = ground, ForeColor = ink, FlatStyle = FlatStyle.Flat, Bounds = place, Font = new Font("Segoe UI Semibold", 10.5f),
        };
        button.FlatAppearance.BorderSize = 0;
        Controls.Add(button);
        return button;
    }
}
