using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace ManjuSetup
{
    internal static class Program
    {
        internal static string Mode = "";
        internal static string Target = "";
        internal static bool Silent = false;
        internal static bool UiCheck = false;
        internal static string LogFile = "";

        [STAThread]
        private static void Main(string[] args)
        {
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (Is(a, "-mode") && i + 1 < args.Length) Mode = args[++i].ToLowerInvariant();
                else if (Is(a, "-target") && i + 1 < args.Length) Target = args[++i];
                else if (Is(a, "-silent")) Silent = true;
                else if (Is(a, "-uicheck")) UiCheck = true;
                else if (Is(a, "-log") && i + 1 < args.Length) LogFile = args[++i];
            }
            if (LogFile.Length == 0) LogFile = Path.Combine(Path.GetTempPath(), "manju_setup.log");
            try { File.WriteAllText(LogFile, "", Encoding.UTF8); } catch { }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try { Application.Run(new SetupForm()); }
            catch (Exception ex) { Note("FATAL " + ex); }
        }

        internal static bool Is(string a, string b)
        {
            return string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
        }

        internal static void Note(string s)
        {
            try { File.AppendAllText(LogFile, s + "\r\n", Encoding.UTF8); } catch { }
        }
    }

    internal static class ComfyFinder
    {
        private static readonly string[] PythonRels = { "\\python\\python.exe", "\\python_embeded\\python.exe", "\\venv\\Scripts\\python.exe" };

        internal static string Clean(string p)
        {
            if (p == null) return "";
            p = p.Trim().Trim('"', ' ');
            while (p.Length > 3 && p.EndsWith("\\")) p = p.Substring(0, p.Length - 1);
            return p;
        }

        internal static bool HasPython(string root)
        {
            foreach (string rel in PythonRels)
            {
                try { if (File.Exists(root + rel)) return true; }
                catch { }
            }
            return false;
        }

        internal static bool IsComfyRoot(string p)
        {
            p = Clean(p);
            if (p.Length < 3) return false;
            try
            {
                if (!Directory.Exists(p)) return false;
                if (!Directory.Exists(Path.Combine(p, "ComfyUI\\custom_nodes"))) return false;
                return HasPython(p);
            }
            catch { return false; }
        }

        internal static List<string> Find()
        {
            List<string> hits = new List<string>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            List<string> bases = new List<string>();
            try
            {
                foreach (DriveInfo d in DriveInfo.GetDrives())
                {
                    if (!d.IsReady) continue;
                    if (d.DriveType != DriveType.Fixed && d.DriveType != DriveType.Removable) continue;
                    bases.Add(d.RootDirectory.FullName);
                }
            }
            catch { }
            string prof = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            bases.Add(Path.Combine(prof, "Desktop"));
            bases.Add(Path.Combine(prof, "Downloads"));
            bases.Add(Path.Combine(prof, "Documents"));

            foreach (string b in bases)
            {
                foreach (string d in TopDirs(b, 2))
                {
                    if (!seen.Add(d)) continue;
                    if (IsComfyRoot(d))
                    {
                        if (!hits.Contains(d)) hits.Add(d);
                        continue;
                    }
                    string nm = Path.GetFileName(d).ToLowerInvariant();
                    if (nm.Contains("comfy"))
                    {
                        foreach (string d2 in TopDirs(d, 1))
                        {
                            if (IsComfyRoot(d2) && !hits.Contains(d2)) hits.Add(d2);
                        }
                    }
                }
            }
            return hits;
        }

        private static List<string> TopDirs(string p, int depth)
        {
            List<string> r = new List<string>();
            try
            {
                if (!Directory.Exists(p)) return r;
                foreach (string d in Directory.GetDirectories(p))
                {
                    r.Add(d);
                    if (depth > 1)
                    {
                        try
                        {
                            foreach (string d2 in Directory.GetDirectories(d))
                            {
                                string nm = Path.GetFileName(d2).ToLowerInvariant();
                                if (nm.Contains("comfy")) r.Add(d2);
                            }
                        }
                        catch { }
                    }
                }
            }
            catch { }
            return r;
        }
    }

    internal sealed class SetupForm : Form
    {
        private readonly RadioButton rbComfy = new RadioButton();
        private readonly RadioButton rbLite = new RadioButton();
        private readonly TextBox txtPath = new TextBox();
        private readonly Button btnBrowse = new Button();
        private readonly Button btnDetect = new Button();
        private readonly Button btnStart = new Button();
        private readonly Button btnClose = new Button();
        private readonly ProgressBar bar = new ProgressBar();
        private readonly TextBox txtLog = new TextBox();
        private readonly Label lblStatus = new Label();
        private readonly Label lblCaption = new Label();
        private readonly Label lblHint = new Label();

        private bool busy;
        private bool finished;
        private string launcher = "";
        private string defaultComfy = "";
        private string defaultLite = "";
        private float k = 1f;

        private static readonly Color Ink = Color.FromArgb(23, 24, 26);
        private static readonly Color Dim = Color.FromArgb(110, 112, 118);
        private static readonly Color Accent = Color.FromArgb(24, 100, 220);

        public SetupForm()
        {
            Font = new Font("Microsoft YaHei UI", 9F);
            Text = "漫剧桌面版 · 一键安装";
            AutoScaleMode = AutoScaleMode.None;
            k = ComputeScale();
            ClientSize = new Size(S(872), S(606));
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.White;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); }
            catch { }

            defaultLite = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "漫剧桌面版");

            Label title = new Label();
            title.Text = "漫剧桌面版 · 一键安装";
            title.Font = new Font("Microsoft YaHei UI", 15F, FontStyle.Bold);
            title.ForeColor = Ink;
            title.SetBounds(S(16), S(14), S(840), S(34));

            Label sub = new Label();
            sub.Text = "不用装 Python，不用装环境。选一种装法，点「开始安装」就行。";
            sub.ForeColor = Dim;
            sub.SetBounds(S(18), S(50), S(840), S(20));

            GroupBox grp = new GroupBox();
            grp.Text = " 安装方式 ";
            grp.ForeColor = Dim;
            grp.SetBounds(S(16), S(78), S(840), S(96));

            rbComfy.Text = "装进已有 ComfyUI（功能全：本机显卡 + 云端都能用）";
            rbComfy.SetBounds(S(16), S(26), S(800), S(22));
            rbComfy.ForeColor = Ink;

            rbLite.Text = "我没有 ComfyUI → 装免安装版（云端出图出片，不需要显卡）";
            rbLite.SetBounds(S(16), S(58), S(800), S(22));
            rbLite.ForeColor = Ink;

            grp.Controls.Add(rbComfy);
            grp.Controls.Add(rbLite);

            lblCaption.SetBounds(S(18), S(184), S(840), S(18));
            lblCaption.ForeColor = Dim;

            txtPath.SetBounds(S(16), S(206), S(580), S(27));
            txtPath.Font = new Font("Consolas", 9.5F);

            btnBrowse.Text = "浏览…";
            btnBrowse.SetBounds(S(604), S(205), S(100), S(28));
            btnBrowse.FlatStyle = FlatStyle.System;

            btnDetect.Text = "自动查找";
            btnDetect.SetBounds(S(712), S(205), S(128), S(28));
            btnDetect.FlatStyle = FlatStyle.System;

            lblHint.SetBounds(S(18), S(240), S(840), S(34));
            lblHint.ForeColor = Dim;

            bar.SetBounds(S(16), S(280), S(840), S(16));
            bar.Style = ProgressBarStyle.Continuous;

            lblStatus.SetBounds(S(18), S(302), S(840), S(18));
            lblStatus.ForeColor = Dim;
            lblStatus.Text = "就绪";

            txtLog.SetBounds(S(16), S(326), S(840), S(200));
            txtLog.Multiline = true;
            txtLog.ReadOnly = true;
            txtLog.ScrollBars = ScrollBars.Vertical;
            txtLog.WordWrap = false;
            txtLog.BackColor = Color.FromArgb(248, 249, 251);
            txtLog.ForeColor = Color.FromArgb(60, 62, 66);
            txtLog.Font = new Font("Consolas", 9F);
            txtLog.BorderStyle = BorderStyle.FixedSingle;

            btnStart.Text = "开始安装";
            btnStart.SetBounds(S(556), S(542), S(150), S(38));
            btnStart.Font = new Font("Microsoft YaHei UI", 10F, FontStyle.Bold);
            btnStart.BackColor = Accent;
            btnStart.ForeColor = Color.White;
            btnStart.FlatStyle = FlatStyle.Flat;
            btnStart.FlatAppearance.BorderSize = 0;

            btnClose.Text = "退出";
            btnClose.SetBounds(S(716), S(542), S(140), S(38));
            btnClose.FlatStyle = FlatStyle.System;

            Controls.Add(title);
            Controls.Add(sub);
            Controls.Add(grp);
            Controls.Add(lblCaption);
            Controls.Add(txtPath);
            Controls.Add(btnBrowse);
            Controls.Add(btnDetect);
            Controls.Add(lblHint);
            Controls.Add(bar);
            Controls.Add(lblStatus);
            Controls.Add(txtLog);
            Controls.Add(btnStart);
            Controls.Add(btnClose);

            rbComfy.Checked = true;
            rbComfy.CheckedChanged += OnModeChanged;
            rbLite.CheckedChanged += OnModeChanged;
            btnBrowse.Click += OnBrowse;
            btnDetect.Click += OnDetectClick;
            btnStart.Click += OnStart;
            btnClose.Click += OnCloseClick;
            Shown += OnShown;
            FormClosing += OnFormClosing;
            ApplyMode();
        }

        private void DumpLayout()
        {
            Program.Note("CLIENT " + ClientSize.Width + "x" + ClientSize.Height + " scale=" + (AutoScaleFactor.Width) + " dpi=" + (CreateGraphics().DpiX));
            int bad = 0;
            int clipped = 0;
            List<Control> all = new List<Control>();
            Collect(this, all);
            foreach (Control c in all)
            {
                Rectangle b = c.Bounds;
                Rectangle r = c.Parent.RectangleToClient(c.Parent.RectangleToScreen(b));
                Rectangle parent = c.Parent.ClientRectangle;
                bool fits = r.Right <= parent.Right && r.Bottom <= parent.Bottom && b.X >= 0 && b.Y >= 0;
                string note = "  " + c.GetType().Name + " [" + c.Text.Replace("\n", " ").Trim() + "] " + b.X + "," + b.Y + " " + b.Width + "x" + b.Height;
                if (!fits) { bad++; note += "  <<< OUT OF BOUNDS"; }
                if ((c is Label || c is Button || c is RadioButton) && c.Text.Length > 0)
                {
                    Size m = TextRenderer.MeasureText(c.Text, c.Font);
                    note += "  text=" + m.Width + "x" + m.Height;
                    if (m.Width > c.Width + 2 || m.Height > c.Height + 2) { clipped++; note += "  <<< TEXT CLIPPED"; }
                }
                Program.Note(note);
            }
            Program.Note("OUT_OF_BOUNDS=" + bad + " TEXT_CLIPPED=" + clipped);
        }

        private static void Collect(Control root, List<Control> into)
        {
            foreach (Control c in root.Controls)
            {
                into.Add(c);
                Collect(c, into);
            }
        }

        private bool IsComfy { get { return rbComfy.Checked; } }

        private static float ComputeScale()
        {
            float dpi = 96f;
            try { using (Graphics g = Graphics.FromHwnd(IntPtr.Zero)) { dpi = g.DpiX; } }
            catch { }
            float s = dpi / 96f;
            try
            {
                Rectangle wa = Screen.PrimaryScreen.WorkingArea;
                float maxW = (wa.Width - 60f) / 872f;
                float maxH = (wa.Height - 60f) / 606f;
                if (s > maxW) s = maxW;
                if (s > maxH) s = maxH;
                if (s < 0.9f) s = 0.9f;
            }
            catch { }
            return s;
        }

        private int S(int v)
        {
            return (int)Math.Round(v * k);
        }

        private void OnShown(object sender, EventArgs e)
        {
            if (Program.UiCheck) { DumpLayout(); Environment.Exit(0); }
            if (Program.Silent)
            {
                Opacity = 0;
                ShowInTaskbar = false;
            }
            if (Program.Mode == "lite") rbLite.Checked = true;
            else if (Program.Mode == "comfy") rbComfy.Checked = true;

            if (Program.Target.Length > 0) txtPath.Text = ComfyFinder.Clean(Program.Target);
            if (Program.Silent) { BeginWork(); return; }

            if (IsComfy && txtPath.Text.Length == 0) DetectAsync();
            txtPath.Focus();
            txtPath.SelectionStart = txtPath.Text.Length;
        }

        private void ApplyMode()
        {
            if (IsComfy)
            {
                lblCaption.Text = "ComfyUI 根目录（那个目录里应当有 ComfyUI 和 python 两个文件夹）";
                lblHint.Text = "例：E:\\ComfyUI-aki\\ComfyUI-aki-v3.2　　找不到就点「自动查找」，或把文件夹拖进来。";
            }
            else
            {
                lblCaption.Text = "安装到哪个文件夹（建议放在空间大的盘，约需 90 MB）";
                lblHint.Text = "装完桌面会出现「漫剧桌面版」，双击即用。第一次用请在「系统设置」里填 API Key。";
                if (txtPath.Text.Length == 0 || txtPath.Text == defaultComfy) txtPath.Text = defaultLite;
            }
            btnDetect.Visible = IsComfy;
            if (IsComfy) btnBrowse.SetBounds(S(604), S(205), S(100), S(28));
            else btnBrowse.SetBounds(S(712), S(205), S(128), S(28));
        }

        private void OnModeChanged(object sender, EventArgs e)
        {
            if (busy) return;
            RadioButton rb = sender as RadioButton;
            if (rb != null && !rb.Checked) return;
            if (!IsComfy && (txtPath.Text.Length == 0 || txtPath.Text == defaultComfy)) txtPath.Text = defaultLite;
            if (IsComfy && txtPath.Text == defaultLite) txtPath.Text = defaultComfy;
            ApplyMode();
        }

        private void OnBrowse(object sender, EventArgs e)
        {
            if (busy) return;
            using (FolderBrowserDialog d = new FolderBrowserDialog())
            {
                d.ShowNewFolderButton = true;
                d.Description = IsComfy ? "选择 ComfyUI 根目录（含 ComfyUI 与 python 两个文件夹）" : "选择安装位置";
                string cur = ComfyFinder.Clean(txtPath.Text);
                if (cur.Length > 0 && Directory.Exists(cur)) d.SelectedPath = cur;
                if (d.ShowDialog(this) == DialogResult.OK)
                {
                    txtPath.Text = d.SelectedPath;
                    if (IsComfy && !ComfyFinder.IsComfyRoot(d.SelectedPath))
                        Log("提示：这个目录里没找到 ComfyUI\\custom_nodes 或 python，可能不是 ComfyUI 根目录。");
                }
            }
        }

        private void OnDetectClick(object sender, EventArgs e)
        {
            if (busy) return;
            DetectAsync();
        }

        private void DetectAsync()
        {
            lblStatus.Text = "正在查找本机 ComfyUI…";
            Thread t = new Thread(delegate()
            {
                List<string> roots = ComfyFinder.Find();
                BeginInvoke((MethodInvoker)delegate
                {
                    lblStatus.Text = "就绪";
                    if (roots.Count == 0)
                    {
                        Log("没有自动找到 ComfyUI。可以点「浏览…」自己指定；电脑上没有 ComfyUI 就选「免安装版」。");
                        return;
                    }
                    for (int i = 0; i < roots.Count; i++) Log("找到 ComfyUI：" + roots[i]);
                    if (txtPath.Text.Length == 0 || !ComfyFinder.IsComfyRoot(txtPath.Text))
                    {
                        txtPath.Text = roots[0];
                        defaultComfy = roots[0];
                    }
                });
            });
            t.IsBackground = true;
            t.Start();
        }

        private void Log(string s)
        {
            if (InvokeRequired) { BeginInvoke((MethodInvoker)delegate { Log(s); }); return; }
            Program.Note(s);
            txtLog.AppendText(s + "\r\n");
        }

        private void Status(string s)
        {
            if (InvokeRequired) { BeginInvoke((MethodInvoker)delegate { Status(s); }); return; }
            lblStatus.Text = s;
        }

        private void Progress(int pct, string s)
        {
            if (InvokeRequired) { BeginInvoke((MethodInvoker)delegate { Progress(pct, s); }); return; }
            if (bar.Style != ProgressBarStyle.Continuous) bar.Style = ProgressBarStyle.Continuous;
            if (pct < 0) pct = 0;
            if (pct > 100) pct = 100;
            bar.Value = pct;
            lblStatus.Text = s;
        }

        private void Marquee(string s)
        {
            if (InvokeRequired) { BeginInvoke((MethodInvoker)delegate { Marquee(s); }); return; }
            bar.Style = ProgressBarStyle.Marquee;
            lblStatus.Text = s;
        }

        private void Tell(string msg)
        {
            if (Program.Silent || Opacity == 0) { Log(msg.Replace("\n", " ")); return; }
            MessageBox.Show(this, msg, "漫剧桌面版", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }

        private void Abort(string msg)
        {
            Tell(msg);
            if (Program.Silent) { Log("SILENT_RESULT=FAIL"); Environment.Exit(2); }
        }

        private void OnStart(object sender, EventArgs e)
        {
            BeginWork();
        }

        private void BeginWork()
        {
            if (busy || finished) return;
            string target = ComfyFinder.Clean(txtPath.Text);
            if (IsComfy)
            {
                if (target.Length == 0)
                {
                    Abort("先填 ComfyUI 根目录，或者点「自动查找」。\n\n电脑上没有 ComfyUI 的话，选上面的「免安装版」。");
                    return;
                }
                if (!ComfyFinder.IsComfyRoot(target))
                {
                    Abort("这个目录不像 ComfyUI 根目录：\n" + target + "\n\n需要同时有 ComfyUI\\custom_nodes 和 python\\python.exe 两个位置。");
                    return;
                }
            }
            else
            {
                if (target.Length < 3) { Abort("先填一个安装文件夹。"); return; }
                try
                {
                    if (Directory.Exists(target))
                    {
                        int n = Directory.GetFileSystemEntries(target).Length;
                        if (n > 0 && !Program.Silent)
                        {
                            if (MessageBox.Show(this, "目标文件夹不是空的：\n" + target + "\n\n继续会覆盖里面的同名文件。继续吗？", "确认",
                                MessageBoxButtons.OKCancel, MessageBoxIcon.Warning) != DialogResult.OK) return;
                        }
                    }
                }
                catch (Exception ex) { Abort("这个文件夹不能用：" + ex.Message); return; }
            }

            busy = true;
            btnStart.Enabled = false;
            btnBrowse.Enabled = false;
            btnDetect.Enabled = false;
            rbComfy.Enabled = false;
            rbLite.Enabled = false;
            txtPath.Enabled = false;
            txtLog.Clear();
            bar.Style = ProgressBarStyle.Continuous;
            bar.Value = 0;

            string mode = IsComfy ? "comfy" : "lite";
            Thread t = new Thread(delegate() { Work(mode, target); });
            t.IsBackground = true;
            t.Start();
        }

        private void Work(string mode, string target)
        {
            string tmp = "";
            try
            {
                Log("漫剧桌面版 · 一键安装");
                Log("方式：" + (mode == "comfy" ? "装进已有 ComfyUI" : "免安装版"));
                Log("目标：" + target);
                Log("");

                if (mode == "comfy")
                {
                    tmp = Path.Combine(Path.GetTempPath(), "manju_pack_" + DateTime.Now.ToString("HHmmss"));
                    Directory.CreateDirectory(tmp);
                    Log("解包到临时目录：" + tmp);
                    ExtractResource("pack.zip", tmp, "解包");
                    string ps1 = Path.Combine(tmp, "tools\\install.ps1");
                    if (!File.Exists(ps1)) throw new Exception("解包后找不到 tools\\install.ps1，安装包可能不完整。");
                    Log("");
                    Log("---- 安装脚本输出 ----");
                    Marquee("正在安装（第一次要 1-3 分钟，请勿关闭窗口）…");
                    int code = RunPowerShell(ps1, target, tmp);
                    Log("---- 安装脚本退出码 " + code + " ----");
                    if (code != 0) throw new Exception("安装脚本返回 " + code + "（详情见上面的输出）。");
                    AfterComfy(target, tmp);
                }
                else
                {
                    ExtractResource("lite.zip", target, "释放文件");
                    AfterLite(target);
                }
                Finish(true, "");
            }
            catch (Exception ex)
            {
                Log("");
                Log("出错：" + ex.Message);
                Finish(false, ex.Message);
            }
            finally
            {
                if (tmp.Length > 0)
                {
                    try { Directory.Delete(tmp, true); } catch { }
                }
            }
        }

        private void ExtractResource(string name, string destDir, string phase)
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            using (Stream zs = asm.GetManifestResourceStream(name))
            {
                if (zs == null) throw new Exception("安装器里缺少 " + name + "，文件可能被杀毒软件删了或下载不完整。");
                using (ZipArchive za = new ZipArchive(zs, ZipArchiveMode.Read))
                {
                    long total = 0;
                    foreach (ZipArchiveEntry e0 in za.Entries) total += e0.Length;
                    long done = 0;
                    int last = -1;
                    byte[] buf = new byte[262144];
                    foreach (ZipArchiveEntry e in za.Entries)
                    {
                        string rel = e.FullName.Replace('/', '\\');
                        if (rel.EndsWith("\\")) continue;
                        string dst = Path.Combine(destDir, rel);
                        string dir = Path.GetDirectoryName(dst);
                        if (dir.Length > 0 && !Directory.Exists(dir)) Directory.CreateDirectory(dir);
                        using (Stream src = e.Open())
                        using (FileStream fs = new FileStream(dst, FileMode.Create, FileAccess.Write, FileShare.None, buf.Length))
                        {
                            int n;
                            while ((n = src.Read(buf, 0, buf.Length)) > 0) fs.Write(buf, 0, n);
                        }
                        try { if (e.LastWriteTime.Year > 1980) File.SetLastWriteTime(dst, e.LastWriteTime.LocalDateTime); }
                        catch { }
                        done += e.Length;
                        int pct = total > 0 ? (int)(done * 100 / total) : 100;
                        if (pct != last)
                        {
                            last = pct;
                            Progress(pct, phase + " " + pct + "%");
                        }
                    }
                }
            }
        }

        private int RunPowerShell(string script, string target, string workDir)
        {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = "powershell.exe";
            psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\" -Target \"" + target + "\"";
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WorkingDirectory = workDir;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;

            using (Process p = new Process())
            {
                p.StartInfo = psi;
                p.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null && e.Data.Length > 0) Log(e.Data); };
                p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null && e.Data.Length > 0) Log(e.Data); };
                p.Start();
                p.BeginOutputReadLine();
                p.BeginErrorReadLine();
                p.WaitForExit();
                return p.ExitCode;
            }
        }

        private void AfterComfy(string root, string tmp)
        {
            launcher = Path.Combine(root, "启动漫剧.cmd");
            if (!File.Exists(launcher)) Log("注意：没找到 " + launcher);

            try
            {
                string keep = Path.Combine(root, "漫剧-卸载");
                Directory.CreateDirectory(Path.Combine(keep, "tools"));
                string un = Path.Combine(tmp, "tools\\uninstall.ps1");
                if (File.Exists(un)) File.Copy(un, Path.Combine(keep, "tools\\uninstall.ps1"), true);
                string cmd = "@echo off\r\nchcp 65001 >nul\r\ntitle 卸载漫剧桌面版\r\npowershell -NoProfile -ExecutionPolicy Bypass -File \"%~dp0tools\\uninstall.ps1\"\r\npause\r\n";
                File.WriteAllText(Path.Combine(keep, "卸载漫剧.cmd"), cmd, new UTF8Encoding(false));
                string meta = "{\r\n  \"root\": " + JsonStr(root) + ",\r\n  \"pack\": \"one-click\",\r\n  \"installed\": \"" + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "\"\r\n}\r\n";
                File.WriteAllText(Path.Combine(keep, "install.json"), meta, new UTF8Encoding(false));
                Log("卸载入口：" + Path.Combine(keep, "卸载漫剧.cmd"));
            }
            catch (Exception ex) { Log("卸载入口没建成（不影响使用）：" + ex.Message); }
        }

        private void AfterLite(string target)
        {
            launcher = Path.Combine(target, "启动漫剧.cmd");
            if (!File.Exists(launcher))
            {
                string py = Path.Combine(target, "python\\python.exe");
                if (!File.Exists(py)) throw new Exception("释放后找不到 启动漫剧.cmd 和 python，安装包可能不完整。");
            }
            try
            {
                string desk = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                CreateShortcut(Path.Combine(desk, "漫剧桌面版.lnk"), launcher, target);
                Log("桌面快捷方式：漫剧桌面版");
            }
            catch (Exception ex) { Log("快捷方式没建成（不影响使用）：" + ex.Message); }
            try
            {
                string meta = "{\r\n  \"root\": " + JsonStr(target) + ",\r\n  \"pack\": \"one-click-lite\",\r\n  \"installed\": \"" + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "\"\r\n}\r\n";
                File.WriteAllText(Path.Combine(target, "install.json"), meta, new UTF8Encoding(false));
            }
            catch { }
        }

        private static string JsonStr(string s)
        {
            return "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
        }

        private static void CreateShortcut(string lnkPath, string targetPath, string workDir)
        {
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(t);
            object sc = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
            Type sct = sc.GetType();
            sct.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { targetPath });
            sct.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { workDir });
            sct.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { "漫剧桌面版" });
            sct.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, new object[0]);
        }

        private void Finish(bool ok, string err)
        {
            BeginInvoke((MethodInvoker)delegate
            {
                busy = false;
                if (ok)
                {
                    finished = true;
                    bar.Style = ProgressBarStyle.Continuous;
                    bar.Value = 100;
                    Status("安装完成");
                    Log("");
                    Log("安装完成。" + (launcher.Length > 0 ? " 启动入口：" + launcher : ""));
                    btnStart.Text = "启动漫剧";
                    btnStart.Enabled = true;
                    btnStart.Click -= OnStart;
                    btnStart.Click += OnLaunch;
                    btnClose.Text = "完成";
                    if (Program.Silent)
                    {
                        Log("SILENT_RESULT=OK");
                        Environment.Exit(0);
                        return;
                    }
                    Tell("安装完成。\n\n桌面双击「漫剧桌面版」就能启动。\n第一次用请在「系统设置」里填 API Key。\n启动后到「媒体」页点「开始体检」，它会告诉你还缺哪些模型文件。");
                }
                else
                {
                    Status("安装失败");
                    bar.Style = ProgressBarStyle.Continuous;
                    btnStart.Enabled = true;
                    rbComfy.Enabled = true;
                    rbLite.Enabled = true;
                    txtPath.Enabled = true;
                    btnBrowse.Enabled = true;
                    btnDetect.Enabled = true;
                    if (Program.Silent)
                    {
                        Log("SILENT_RESULT=FAIL");
                        Environment.Exit(1);
                        return;
                    }
                    MessageBox.Show(this, "安装没成功：" + err + "\n\n详细信息见下面的日志。", "安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
            });
        }

        private void OnLaunch(object sender, EventArgs e)
        {
            try
            {
                if (launcher.Length > 0 && File.Exists(launcher))
                {
                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = launcher;
                    psi.WorkingDirectory = Path.GetDirectoryName(launcher);
                    psi.UseShellExecute = true;
                    Process.Start(psi);
                }
                else
                {
                    MessageBox.Show(this, "没找到启动入口，请到安装目录里双击「启动漫剧.cmd」。", "漫剧桌面版", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, "启动失败：" + ex.Message, "漫剧桌面版", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void OnCloseClick(object sender, EventArgs e)
        {
            if (busy)
            {
                if (MessageBox.Show(this, "安装还在进行，现在关掉会中断。确定退出吗？", "确认", MessageBoxButtons.OKCancel, MessageBoxIcon.Warning) != DialogResult.OK) return;
            }
            Close();
        }

        private void OnFormClosing(object sender, FormClosingEventArgs e)
        {
            if (busy && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
            }
        }
    }
}
