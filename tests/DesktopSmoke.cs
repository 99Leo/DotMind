using System;
using System.IO;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows.Forms;

// Run the packaged entry point in a disposable workspace, without any test hooks in the app.
static class DesktopSmoke
{
    static string step = "start";
    static bool requestedClose;
    static bool reopening;

    [STAThread]
    static int Main()
    {
        string home = AppDomain.CurrentDomain.BaseDirectory;
        Directory.SetCurrentDirectory(home);
        if (!File.Exists("isolated.test")) return 2;
        reopening = File.Exists("reopen.test");
        if (Directory.Exists("draft") != reopening) return 2;
        Application.Idle += Inspect;
        try
        {
            var assembly = Assembly.LoadFrom("DotMind.exe");
            assembly.EntryPoint.Invoke(null, null);
            if (!requestedClose) throw new Exception("Unexpected early exit");
            var saved = File.ReadAllText(@"draft\项目规划\project.json");
            if (File.ReadAllText(@"draft\.workspace.json").Contains("test-temporary-key"))
                throw new Exception("A temporary API key was persisted");
            if (!saved.Contains("退出前的编辑") || !saved.Contains("\"layout\":\"tree\"") || !saved.Contains("\"theme\":\"ocean\""))
                throw new Exception("Last edit, layout or theme was lost");
            var ideas = File.ReadAllText(@"draft\头脑风暴\project.json");
            var notes = File.ReadAllText(@"draft\读书笔记\project.json");
            if (!ideas.Contains("\"template\":\"ideas\"") || !ideas.Contains("邀请读者试用") || !ideas.Contains("\"role\":\"shortlist\"")
                || !notes.Contains("\"template\":\"notes\"") || !notes.Contains("第二章 观察") || !notes.Contains("P.42")
                || !notes.Contains("带着问题观察") || !notes.Contains("下次先列出问题") || !notes.Contains("\"role\":\"reflection\"")
                || !saved.Contains("\"template\":\"plan\"") || File.ReadAllText(@"draft\未命名项目\project.json").Contains("\"template\""))
                throw new Exception("Saved project did not preserve its template or entries");
            if (!saved.Contains("\"displayWidth\":176") || !saved.Contains("\"displayHeight\":176"))
                throw new Exception("Resized thumbnail was not saved");
            if (!saved.Contains("media/") || saved.Contains("base64") || saved.Contains("mediaData")
                || Directory.GetFiles(@"draft\项目规划\media").Length != 2)
                throw new Exception("Expected two media files and a compact project file");
            File.AppendAllText("result.txt", "saved before closing");
            return 0;
        }
        catch (Exception ex) { File.AppendAllText("result.txt", step + ": " + ex); return 1; }
    }

    static async void Inspect(object sender, EventArgs args)
    {
        if (Application.OpenForms.Count == 0) return;
        Application.Idle -= Inspect;
        try
        {
            var window = Application.OpenForms[0];
            dynamic view = window.Controls[0];
            step = "initializing desktop component";
            for (int i = 0; i < 150 && view.CoreWebView2 == null; ++i) await Task.Delay(100);
            await WaitFor(view, ".library .templates .plan");
            await WaitFor(view, ".brand", "DotMind");
            await CheckDecoded(view, "document.title === '我的项目 · DotMind'");
            if (reopening)
            {
                await WaitFor(view, ".map-select", "项目规划");
                await view.ExecuteScriptAsync("document.querySelector('.map-select').click()");
                await WaitFor(view, ".topic.root .label", "退出前的编辑");
                await WaitFor(view, ".workflow.plan .count", "完成 0/3");
                await WaitForThumbnail(view);
                await CheckDecoded(view, "document.querySelector('.topic.root .picture').offsetWidth === 176");
                await Click(view, ".topic.root .badge");
                await WaitFor(view, "dialog .file", "节点配图.png");
                await Click(view, "dialog .row:nth-child(2) .file");
                await WaitFor(view, "dialog audio");
                await Click(view, "dialog header button");
                requestedClose = true;
                window.Close();
                return;
            }
            await TestQuickStart(view);
            await CreateProject(view, "plan");
            await CheckDecoded(view, "document.title === '项目规划 · DotMind'");
            await WaitFor(view, ".save-status", "已保存");
            if (!File.Exists(@"draft\项目规划\project.json")) throw new Exception("Save did not create a project");
            await TestThemePreview(view);
            await TestTaskProgress(view);
            await TestMedia(view);
            await TestImage(view);
            await TestPortableExport(view);
            await TestAssistant(view);
            await view.ExecuteScriptAsync("document.querySelector('.topic.root .label').dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))");
            await WaitFor(view, "textarea.topic-input");
            step = "closing during an unconfirmed edit";
            await view.ExecuteScriptAsync("var t=document.querySelector('textarea.topic-input'); t.focus(); t.value='退出前的编辑'; t.dispatchEvent(new Event('input',{bubbles:true}))");
            requestedClose = true;
            File.AppendAllText("result.txt", step + "\n");
            window.Close();
        }
        catch (Exception ex)
        {
            File.AppendAllText("result.txt", step + ": " + ex);
            if (Application.OpenForms.Count > 0) Application.OpenForms[0].Dispose();
            Environment.Exit(1);
        }
    }

    static async Task CreateProject(dynamic view, string template)
    {
        await Click(view, ".templates ." + template);
        await Click(view, ".modal .primary:enabled");
        await WaitFor(view, ".topic.root .label");
        await WaitFor(view, ".save-status", "已保存");
    }

    static async Task TestQuickStart(dynamic view)
    {
        await CreateProject(view, "blank");
        await CheckDecoded(view, "document.querySelectorAll('.topic').length === 1 && !document.querySelector('.workflow')");
        await Click(view, ".breadcrumb .back");

        await CreateProject(view, "ideas");
        await view.ExecuteScriptAsync(@"
            window.fillField = (selector, value) => {
                const field = document.querySelector(selector);
                field.value = value;
                field.dispatchEvent(new Event('input', {bubbles:true}));
            };
            fillField('.workflow.ideas input', '邀请读者试用')");
        await Click(view, ".capture button:enabled");
        await WaitFor(view, ".topic.selected .label", "邀请读者试用");
        await Click(view, ".workflow.ideas .action:enabled", "选入方案");
        await WaitFor(view, ".workflow.ideas .count", "已选 1");
        await WaitFor(view, ".workflow.ideas .action", "放回灵感池");
        await WaitFor(view, ".save-status", "已保存");
        await Click(view, ".breadcrumb .back");

        await CreateProject(view, "notes");
        await Click(view, ".workflow.notes button", "新增章节");
        await WaitFor(view, "dialog.entry[open] input");
        await view.ExecuteScriptAsync("fillField('dialog.entry input', '第二章 观察')");
        await Click(view, "dialog.entry .primary:enabled", "创建章节");
        await WaitFor(view, ".topic.selected[data-role=chapter]", "第二章 观察");
        await CheckDecoded(view, "!document.querySelector('dialog.entry')");
        await Click(view, ".workflow.notes .primary", "记摘录");
        await WaitFor(view, "dialog.entry[open] p", "第二章 观察");
        await view.ExecuteScriptAsync(@"
            fillField('dialog.entry textarea', '带着问题观察');
            fillField('dialog.entry input', '42');
            fillField('dialog.entry label:last-of-type textarea', '下次先列出问题')");
        await Click(view, "dialog.entry .primary:enabled", "保存摘录");
        await WaitFor(view, ".topic.selected[data-role=quote]", "P.42");
        await WaitFor(view, ".topic[data-role=reflection]", "下次先列出问题");
        await WaitFor(view, ".save-status", "已保存");
        await Click(view, ".breadcrumb .back");
    }

    static async Task TestTaskProgress(dynamic view)
    {
        await WaitFor(view, ".workflow.plan .count", "完成 0/3");
        await Click(view, ".topic[data-stage=todo] .label");
        await Click(view, ".stages .doing");
        await Click(view, ".topic.selected[data-stage=doing] .task-check");
        await WaitFor(view, ".workflow.plan .count", "完成 1/3");
        await WaitFor(view, ".topic.selected[data-stage=done] [aria-checked=true]");
        await Click(view, "button[aria-label=撤销]:enabled");
        await WaitFor(view, ".topic.selected[data-stage=doing]");
        await WaitFor(view, ".workflow.plan .count", "完成 0/3");
        await Click(view, "button[aria-label=撤销]:enabled");
        await WaitFor(view, ".topic.selected[data-stage=todo]");
        await Click(view, ".topic.root .label");
        await WaitFor(view, ".topic.root.selected");
        await WaitFor(view, ".save-status", "已保存");
    }

    static async Task WaitForThumbnail(dynamic view)
    {
        await WaitFor(view, ".topic.root .photo img");
        for (int i = 0; i < 60; ++i)
        {
            if (await view.ExecuteScriptAsync("document.querySelector('.topic.root .photo img')?.naturalWidth===8") == "true") return;
            await Task.Delay(100);
        }
        throw new Exception("Thumbnail was not decoded");
    }

    static async Task CheckDecoded(dynamic view, string expression)
    {
        for (int i = 0; i < 60; ++i)
        {
            if (await view.ExecuteScriptAsync(expression) == "true") return;
            await Task.Delay(100);
        }
        throw new Exception("Desktop check failed: " + expression);
    }

    static async Task TestThemePreview(dynamic view)
    {
        const string paper = "getComputedStyle(document.querySelector('.viewport')).backgroundColor";
        const string selected = ".palette button[aria-pressed=true]";
        const string tree = ".formatting .choices:not(.palette) button[aria-pressed=true]";
        await Click(view, "button[aria-label=样式]");
        await WaitFor(view, tree, "组织结构图");
        await WaitFor(view, selected, "海岸");
        string original = await view.ExecuteScriptAsync(paper);
        await view.ExecuteScriptAsync("document.querySelector('.palette button:first-child').dispatchEvent(new MouseEvent('mouseenter'))");
        await CheckDecoded(view, paper + " !== " + original);
        await WaitFor(view, selected, "海岸");
        await view.ExecuteScriptAsync("document.querySelector('.palette').dispatchEvent(new MouseEvent('mouseleave'))");
        await CheckDecoded(view, paper + " === " + original);
        await WaitFor(view, "button[aria-label=撤销]:disabled");

        await Click(view, ".palette button:first-child", "鸢尾");
        await WaitFor(view, selected, "鸢尾");
        await WaitFor(view, tree, "组织结构图");
        await CheckDecoded(view, paper + " !== " + original);
        await Click(view, "button[aria-label=撤销]:enabled");
        await CheckDecoded(view, paper + " === " + original);
        await WaitFor(view, "button[aria-label=撤销]:disabled");
        await WaitFor(view, ".topic.root.down");
        await WaitFor(view, ".save-status", "已保存");
    }

    static async Task TestMedia(dynamic view)
    {
        if (!view.AllowExternalDrop) throw new Exception("External file drop disabled");
        step = "dropping a picture and audio onto the root topic";
        await view.ExecuteScriptAsync(@"
            (() => {
              const canvas = document.createElement('canvas');
              canvas.width = canvas.height = 8;
              canvas.getContext('2d').fillRect(0,0,8,8);
              const raw = Uint8Array.from(atob(canvas.toDataURL().split(',')[1]), c => c.charCodeAt(0));
              const dt = new DataTransfer();
              dt.items.add(new File([raw], '节点配图.png', {type:'image/png'}));
              // A silent WAV file larger than one transfer block.
              const wav = new Uint8Array(400044), v = new DataView(wav.buffer);
              const text = (at,s) => wav.set(new TextEncoder().encode(s),at);
              text(0,'RIFF'); v.setUint32(4,wav.length-8,true); text(8,'WAVEfmt ');
              v.setUint32(16,16,true); v.setUint16(20,1,true); v.setUint16(22,1,true);
              v.setUint32(24,44100,true); v.setUint32(28,88200,true); v.setUint16(32,2,true);
              v.setUint16(34,16,true); text(36,'data'); v.setUint32(40,wav.length-44,true);
              dt.items.add(new File([wav], '语音.wav', {type:'audio/wav'}));
              v.setUint32(24,22050,true); v.setUint32(28,44100,true);
              window.anotherClip = new File([wav], '第二段.wav', {type:'audio/wav'});
              const target = document.querySelector('.topic.root .label');
              const fire = (type, el=target) => el.dispatchEvent(new DragEvent(type, {dataTransfer:dt, bubbles:true, cancelable:true}));
              window.dropGuarded = !fire('drop', document.querySelector('.viewport'));
              fire('dragenter'); fire('dragover');
              window.sendDrop = () => fire('drop');
            })()");
        await CheckDecoded(view, "window.dropGuarded && !!document.querySelector('.topic.root.receiving')");
        await view.ExecuteScriptAsync("window.sendDrop(); delete window.sendDrop");
        await WaitForThumbnail(view);
        await CheckDecoded(view, "!document.querySelector('dialog.quick, .receiving')");
        await TestPlayer(view, "audio");
        await Click(view, "button[aria-label=多媒体]");
        await WaitFor(view, "dialog h2", "主题多媒体");
        await Click(view, "dialog .row:nth-child(2) .file", "语音.wav");
        await WaitFor(view, "dialog audio");
        await CheckDecoded(view, "document.querySelector('dialog audio')?.duration > 4");
        await Click(view, "dialog .row:first-child .file");
        await WaitFor(view, "dialog img");
        await view.ExecuteScriptAsync(@"(() => {
          const dt = new DataTransfer(), picker = document.querySelector('dialog input[type=file]');
          dt.items.add(window.anotherClip); delete window.anotherClip;
          picker.files = dt.files; picker.dispatchEvent(new Event('change',{bubbles:true}));
        })()");
        await WaitFor(view, "dialog .row:nth-child(3)", "第二段.wav");
        await Click(view, "dialog header button");
        await Press(view, ".topic.root button[aria-label=下一段音频]");
        await WaitFor(view, ".topic.root .caption", "第二段.wav");
        await CheckDecoded(view, "document.querySelector('.topic.root audio')?.duration > 8");
        await Press(view, ".topic.root .toggle");
        await CheckDecoded(view, "document.querySelector('.topic.root audio')?.paused === false");
        await Press(view, ".topic.root button[aria-label=上一段音频]");
        await WaitFor(view, ".topic.root .caption", "语音.wav");
        await CheckDecoded(view, "document.querySelector('.topic.root audio')?.duration < 5 && document.querySelector('.topic.root audio').paused");
        await Click(view, "button[aria-label=撤销]");
        await CheckDecoded(view, "!document.querySelector('.topic.root .next')");
        await WaitForThumbnail(view);
        await WaitFor(view, ".save-status", "已保存");
        await Click(view, ".topic.root .badge");
        await Click(view, "dialog .row:nth-child(2) .remove");
        await WaitFor(view, "dialog header small", "1 / 8");
        await Click(view, "dialog header button");
        await WaitFor(view, ".save-status", "已保存");
        if (Directory.GetFiles(@"draft\项目规划\media").Length != 1) throw new Exception("Media not removed");
        await Click(view, "button[aria-label=撤销]");
        await WaitFor(view, ".topic.root .badge .counts span:nth-child(2)");
        await WaitFor(view, ".save-status", "已保存");
        if (Directory.GetFiles(@"draft\项目规划\media").Length != 2) throw new Exception("Media not restored");
        await Click(view, ".view-switch button:last-child");
        await WaitFor(view, ".outline .topic.main");
        step = "dropping a locally generated WebM clip onto a different topic in the outline";
        await view.ExecuteScriptAsync(@"
            (() => {
              // Deterministic 32 x 32 WebM with two solid-color VP8 frames over five seconds.
              const bytes = Uint8Array.from(atob('GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZ0DBFUmpZqAq17GDmJaATYCEVGVzdFdBhFRlc3REiYhAf0AAAAAAABZUrmubrpnXgQFzxYEBg4EBhoVWX1ZQOOCGsIEguoEgH0O2dffngQCjuIEAAIDwAgCdASogACAAPm0ylUekIyIhKAgAgA2JZQAARXDkAAD+4Ll//+Wf/5Rf7yupcqu+QIAAo7iBAPqA8AIAnQEqIAAgAD5tMpVHpCMiISgIAIANiWUAAEVw5AAA/uC5f//ln/+UX+8rqXKrvkCAAA=='), c=>c.charCodeAt(0));
              const dt=new DataTransfer();
              dt.items.add(new File([bytes],'短片.webm',{type:'video/webm'}));
              const target = document.querySelector('.topic.main .label');
              for (const type of ['dragover','drop']) target.dispatchEvent(new DragEvent(type,{dataTransfer:dt,bubbles:true,cancelable:true}));
            })()");
        await WaitFor(view, ".outline .topic.main.selected .node-player video");
        await CheckDecoded(view, "document.querySelector('.outline .node-player video').videoWidth === 32");
        await Click(view, ".view-switch button:first-child");
        await WaitFor(view, ".ratio");
        await TestPlayer(view, "video");
        await Click(view, ".topic.main.selected .badge");
        await WaitFor(view, "dialog video");
        await CheckDecoded(view, "document.querySelector('dialog video')?.videoWidth === 32");
        await Click(view, "dialog .row:first-child .remove");
        await WaitFor(view, "dialog header small", "0 / 8");
        await Click(view, "dialog header button");
        await WaitFor(view, ".save-status", "已保存");
    }

    static async Task Press(dynamic view, string selector)
    {
        int[] point = await Center(view, selector);
        await Mouse(view, "mousePressed", point[0], point[1]);
        await Mouse(view, "mouseReleased", point[0], point[1]);
    }

    static async Task TestPlayer(dynamic view, string kind)
    {
        string box = ".topic.selected .node-player." + kind;
        string media = "document.querySelector('" + box + " " + kind + "')";
        await WaitFor(view, box + " " + kind);
        await CheckDecoded(view, media + ".duration > 4 && !document.querySelector('" + box + " input').disabled");
        await Press(view, box + " .toggle");
        await CheckDecoded(view, "!" + media + ".paused && " + media + ".currentTime > 0");
        await Press(view, box + " .toggle");
        await CheckDecoded(view, media + ".paused");
        step = "scrubbing " + kind + " on the topic";
        int[] slider = await Center(view, box + " input");
        await Mouse(view, "mousePressed", slider[0] - 10, slider[1]);
        await Mouse(view, "mouseMoved", slider[0] + 6, slider[1]);
        await Mouse(view, "mouseReleased", slider[0] + 6, slider[1]);
        await CheckDecoded(view, media + ".currentTime > " + media + ".duration * 0.52 && " + media + ".paused");
        await CheckDecoded(view, "!document.querySelector('dialog, .panning, .moving, textarea.topic-input')");
        if (kind == "audio") return;

        step = "entering desktop video fullscreen";
        Form window = view.FindForm();
        var before = window.Bounds;
        var state = window.WindowState;
        var monitor = Screen.FromControl(window).Bounds;
        await Press(view, box + " .fullscreen");
        await CheckDecoded(view, "!!document.querySelector('" + box + ".full:popover-open')");
        for (int i = 0; i < 40 && window.FormBorderStyle != FormBorderStyle.None; ++i) await Task.Delay(50);
        if (window.FormBorderStyle != FormBorderStyle.None || window.Bounds != monitor)
            throw new Exception("Video did not fill the screen: " + window.Bounds + " vs " + monitor);
        await CheckDecoded(view, media + ".currentTime > 2 && Math.abs(" + media + ".getBoundingClientRect().width - innerWidth) <= 1");
        await WaitFor(view, box + " button[aria-label=退出全屏]");
        await Press(view, box + " .toggle");
        await CheckDecoded(view, "!" + media + ".paused");
        await Press(view, box + " .fullscreen");
        await CheckDecoded(view, "!document.querySelector('.node-player.full')");
        for (int i = 0; i < 40 && window.FormBorderStyle == FormBorderStyle.None; ++i) await Task.Delay(50);
        if (window.FormBorderStyle != FormBorderStyle.Sizable || window.Bounds != before || window.WindowState != state)
            throw new Exception("Desktop window was not restored");
        await CheckDecoded(view, "!" + media + ".paused && " + media + ".currentTime > 2");
        await Press(view, box + " .toggle");
        await CheckDecoded(view, media + ".paused");

        step = "leaving fullscreen with Escape";
        await Press(view, box + " .fullscreen");
        await WaitFor(view, ".node-player.full");
        await view.CoreWebView2.CallDevToolsProtocolMethodAsync("Input.dispatchKeyEvent",
            "{\"type\":\"keyDown\",\"key\":\"Escape\",\"code\":\"Escape\",\"windowsVirtualKeyCode\":27}");
        await CheckDecoded(view, "!document.querySelector('.node-player.full') && " + media + ".paused");
    }

    static async Task TestImage(dynamic view)
    {
        await Click(view, ".topic.root .label");
        await Click(view, ".ratio");
        await CheckDecoded(view, "document.querySelector('.topic.root .picture').offsetWidth === 126");
        // Let WebView2 perform hit testing and pointer capture while the layout changes.
        step = "resizing an image inside the node";
        int[] handle = await Center(view, ".topic.root .resize-handle");
        int x = handle[0], y = handle[1];
        await Mouse(view, "mousePressed", x, y);
        await Mouse(view, "mouseMoved", x + 24, y + 24);
        await WaitFor(view, ".topic.root .size", "150 × 150");
        await view.ExecuteScriptAsync("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',cancelable:true}))");
        await Mouse(view, "mouseReleased", x + 24, y + 24);
        int[] reset = await Center(view, ".topic.root .resize-handle");
        if (x != reset[0] || y != reset[1]) throw new Exception("Cancelling a resize moved the picture");
        await Mouse(view, "mousePressed", x, y);
        await Mouse(view, "mouseMoved", x + 24, y + 24);
        await Mouse(view, "mouseMoved", x + 50, y + 50);
        await Mouse(view, "mouseReleased", x + 50, y + 50);
        string width = "document.querySelector('.topic.root .picture').offsetWidth";
        await CheckDecoded(view, width + "===176");
        await Click(view, "button[aria-label=撤销]");
        await CheckDecoded(view, width + "===126");
        await Click(view, "button[aria-label=重做]");
        await CheckDecoded(view, width + "===176");
        // Drag an actual file from the isolated project directory into the desktop renderer.
        string path = Path.GetFullPath("第二张图片.png");
        string png = await view.ExecuteScriptAsync(@"(() => {
          const c = document.createElement('canvas'); c.width=16; c.height=8;
          return c.toDataURL().split(',')[1];
        })()");
        File.WriteAllBytes(path, Convert.FromBase64String(png.Trim('"')));
        step = "dropping a local PNG onto a topic with existing media";
        int[] center = await Center(view, ".topic.root .picture");
        foreach (var type in new[] { "dragEnter", "dragOver", "drop" })
            await view.CoreWebView2.CallDevToolsProtocolMethodAsync("Input.dispatchDragEvent",
                "{\"type\":\"" + type + "\"," + "\"x\":" + center[0] + ",\"y\":" + center[1] + ",\"data\":{\"items\":[],\"files\":[\""
                + path.Replace("\\","\\\\") + "\"],\"dragOperationsMask\":1}}");
        await Click(view, ".topic.root button[aria-label=下一张节点图片]");
        await CheckDecoded(view, "document.querySelector('.topic.root .photo img')?.naturalWidth===16");
        await CheckDecoded(view, width + "===168");
        int[] pos = await Center(view, ".topic.root .photo");
        for (int count = 1; count <= 2; ++count) {
            await Mouse(view, "mousePressed", pos[0], pos[1], count);
            await Mouse(view, "mouseReleased", pos[0], pos[1], count);
        }
        await WaitFor(view, ".image-viewer h2", "第二张图片.png");
        await Click(view, ".image-viewer button[aria-label=上一张]");
        await WaitFor(view, ".image-viewer h2", "节点配图.png");
        await WaitFor(view, "dialog.image-viewer .stage img");
        await WaitFor(view, "dialog.image-viewer output");
        await CheckDecoded(view, "document.querySelector('.image-viewer img').getBoundingClientRect().width>176");
        await Click(view, ".image-viewer button[aria-label=原图]");
        await WaitFor(view, ".image-viewer output", "100%");
        await Click(view, ".image-viewer button[aria-label=放大]");
        await WaitFor(view, ".image-viewer output", "125%");
        await Click(view, ".image-viewer button[aria-label=关闭大图]");
        await CheckDecoded(view, "!document.querySelector('dialog,textarea.topic-input')");
        await Click(view, "button[aria-label=撤销]");
        await WaitForThumbnail(view);
        await CheckDecoded(view, width + "===176 && !document.querySelector('.topic.root .step')");
        await WaitFor(view, ".save-status", "已保存");
    }

    static async Task<int[]> Center(dynamic view, string selector)
    {
        string xy = await view.ExecuteScriptAsync(@"(() => {
          const r=document.querySelector('" + selector + @"').getBoundingClientRect();
          return [Math.round(r.left+r.width/2),Math.round(r.top+r.height/2)];
        })()");
        return Array.ConvertAll(xy.Trim('[',']').Split(','), int.Parse);
    }

    static async Task Mouse(dynamic view, string type, int x, int y, int count = 1)
    {
        await view.CoreWebView2.CallDevToolsProtocolMethodAsync("Input.dispatchMouseEvent",
            "{\"type\":\"" + type + "\",\"x\":" + x + ",\"y\":" + y + ",\"button\":\"left\",\"buttons\":" +
            (type == "mouseReleased" ? 0 : 1) + ",\"clickCount\":" + count + "}");
    }

    static async Task TestPortableExport(dynamic view)
    {
        // Feed the exact exported Blob back into the picker without opening an OS dialog.
        await view.ExecuteScriptAsync(@"
            (() => {
              const create = URL.createObjectURL, click = HTMLAnchorElement.prototype.click;
              URL.createObjectURL = function(blob) {
                if (blob.type === 'application/json') {
                    window.portableProject = blob;
                    blob.slice(0, 80).text().then(text => window.exportBrand = text.includes('""format"":""dotmind""'));
                }
                return create.call(URL, blob);
              };
              HTMLAnchorElement.prototype.click = function() {
                URL.createObjectURL = create;
                HTMLAnchorElement.prototype.click = click;
                const input = document.querySelector('.top-actions input[type=file]');
                const dt = new DataTransfer();
                dt.items.add(new File([window.portableProject], this.download, {type:'application/json'}));
                input.files = dt.files;
                input.dispatchEvent(new Event('change', {bubbles:true}));
              };
            })()");
        await Click(view, ".top-actions .menu-anchor .top-button", "导出");
        await Click(view, ".popup-menu button:first-child", "JSON");
        await WaitFor(view, ".modal .primary", "导入并打开");
        await WaitFor(view, "#save-location", "2 个媒体文件");
        await CheckDecoded(view, "window.exportBrand && window.portableProject.size > 530000");
        await Click(view, ".modal-close");
    }

    static async Task TestAssistant(dynamic view)
    {
        // The real packaged catalog is read first. All downloads and inference calls are fakes.
        await Click(view, ".top-button.ai");
        await Click(view, ".call-options button:first-child");
        foreach (var name in new[] { "MiniCPM5 1B", "MiniCPM5 2B", "LFM2.5 350M", "LFM2.5 1.2B Instruct" })
            await WaitFor(view, ".catalog", name);
        string installed = await view.ExecuteScriptAsync(@"
            const original = window.fetch, operations = [];
            let state = 'idle', percent = 50, failFirstPoll = true;
            const id = document.querySelector('.model-row input:checked').value;
            if (id !== 'minicpm5-1b') throw Error('Incorrect default local model');
            window.fetch = async (url, options = {}) => {
              const response = data => new Response(JSON.stringify(data));
              const body = JSON.parse(options.body || '{}');
              if (url === '/api/brainstorm') {
                const c = body.config;
                if (c.provider === 'openai' && c.apiKey === 'test-temporary-key') return response({ suggestions: [{content:'API 返回结果'}] });
                if (c.provider === 'local' && c.localModel === id && !c.apiKey) return response({ device:'CPU', suggestions: [{content:'本机返回结果'}] });
                throw Error('Incorrect request');
              }
              if (url.startsWith('/api/local-models/')) {
                if (body.modelId !== id) throw Error('Incorrect model');
                const action = url.split('/').pop();
                operations.push(action);
                if (action === 'resume') percent += 25;
                state = {deploy:'running', pause:'paused', resume:percent === 100 ? 'ready' : 'running', delete:'idle'}[action];
                return response({status:action==='pause' ? 'paused' : action==='delete' ? 'deleted' : 'started'});
              }
              if (url.startsWith('/api/local-models') && state === 'running' && failFirstPoll) {
                failFirstPoll = false;
                throw new TypeError('Test transient status error');
              }
              if (url.startsWith('/api/local-models')) return response({
                models: [{id, name:'MiniCPM5 1B', vramMb:3072, sizeGb:2.17, ready:state==='ready', hasFiles:state!=='idle'}],
                hardware:{supportedPython:true, runtime:'cpu', gpus:[]},
                deployment:{status:state, modelId:id, stage:state==='paused'?'下载已暂停':'测试进度',
                  scope:'model-total',downloadedBytes:percent,totalBytes:100,bytesPerSecond:50}
              });
              return original(url, options);
            };
            true");
        if (installed != "true") throw new Exception("No isolated model fixtures");
        const string action = ".model-row:first-child .actions button:first-child";
        await Click(view, action, "下载");
        // A missed status update must leave pause available, and polling must recover.
        await WaitFor(view, ".modal .transfer", "暂停下载");
        await WaitFor(view, ".modal .progress-heading", "50%");
        await view.ExecuteScriptAsync("document.querySelector('.modal').scrollTop=9999");
        await Press(view, ".modal .transfer");
        await WaitFor(view, ".catalog", "已暂停");
        await WaitFor(view, ".modal .progress-heading", "50%");
        await Click(view, ".modal-close");
        await WaitFor(view, ".background-download .transfer", "继续下载");
        await Press(view, ".background-download .transfer");
        await WaitFor(view, ".background-download .progress-heading", "75%");
        await Press(view, ".background-download .transfer");
        await WaitFor(view, ".background-download", "下载已暂停");
        await Click(view, ".call-options button:first-child");
        await WaitFor(view, ".modal .progress-heading", "75%");
        await Click(view, action, "继续下载");
        await Click(view, ".modal .primary:enabled", "使用本地模型生成");
        await WaitFor(view, ".inspiration-panel .preview", "本机返回结果");
        await Click(view, ".call-options button:last-child");
        await WaitFor(view, "#api-key");
        await view.ExecuteScriptAsync("var k=document.querySelector('#api-key'); k.value='test-temporary-key'; k.dispatchEvent(new Event('input',{bubbles:true}))");
        await Click(view, ".modal .primary:enabled", "使用 API 生成");
        await WaitFor(view, ".inspiration-panel .preview", "API 返回结果");
        await Click(view, ".call-options button:first-child");
        await Click(view, ".actions .remove");
        await Click(view, ".actions .confirm");
        await WaitFor(view, ".notice", "已删除");
        string passed = await view.ExecuteScriptAsync("operations.join(',')==='deploy,pause,resume,pause,resume,delete'");
        if (passed != "true") throw new Exception("Download controls out of order");
        await Click(view, ".modal-close");
        await Click(view, ".top-button.ai");
    }

    static async Task Click(dynamic view, string selector, string content = "")
    {
        await WaitFor(view, selector, content);
        await view.ExecuteScriptAsync("document.querySelector('" + selector + "').click()");
    }

    static async Task WaitFor(dynamic view, string selector, string content = "")
    {
        step = selector + " " + content;
        File.AppendAllText("result.txt", step + "\n");
        string expression = "Boolean(document.querySelector('" + selector + "')?.textContent.includes('" + content + "'))";
        for (int i = 0; i < 80; ++i)
        {
            string result = await view.ExecuteScriptAsync(expression);
            if (result == "true") return;
            await Task.Delay(100);
        }
        string page = await view.ExecuteScriptAsync("document.body.innerText.slice(0,300)");
        throw new Exception("Missing " + step + " in " + page);
    }
}
