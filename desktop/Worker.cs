using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Microsoft.Win32.SafeHandles;

// JSON lines over anonymous pipes. Nothing listens on a network interface.
internal sealed class Worker : IDisposable
{
    internal sealed class Reply
    {
        public int id { get; set; }
        public int status { get; set; }
        public string body { get; set; }
    }

    readonly ConcurrentDictionary<int, TaskCompletionSource<Reply>> pending =
        new ConcurrentDictionary<int, TaskCompletionSource<Reply>>();
    readonly SafeFileHandle job = WorkerJob.Create();
    readonly Process child = new Process();
    readonly string mediaTemp = Path.Combine(Program.Cache, "media-" + Guid.NewGuid().ToString("N"));
    readonly SemaphoreSlim writeLock = new SemaphoreSlim(1);
    readonly StreamWriter input;
    int sequence;
    volatile bool closed;

    public Worker(string app, string python)
    {
        var start = new ProcessStartInfo(python, "-I -B -u desktop_bridge.py") {
            WorkingDirectory = Path.Combine(app, "backend"), UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        start.EnvironmentVariables["SPARK_MIND_HOME"] = Program.Home;
        start.EnvironmentVariables["SPARK_MIND_MEDIA_TEMP"] = mediaTemp;
        start.EnvironmentVariables.Remove("PYTHONHOME");
        start.EnvironmentVariables.Remove("PYTHONPATH");
        child.StartInfo = start;
        try
        {
            child.Start();
            if (!WorkerJob.AssignProcessToJobObject(job, child.Handle))
            {
                child.Kill();
                throw new IOException("无法创建应用的后台任务。");
            }
            child.BeginErrorReadLine();
            input = new StreamWriter(child.StandardInput.BaseStream, new UTF8Encoding(false)) { AutoFlush = true };
            var output = child.StandardOutput;
            Task.Factory.StartNew(() => ReadReplies(output), TaskCreationOptions.LongRunning);
        }
        catch { Dispose(); throw; }
    }

    static JavaScriptSerializer Serializer()
    {
        return new JavaScriptSerializer { MaxJsonLength = 64 * 1024 * 1024 };
    }

    void ReadReplies(StreamReader output)
    {
        try
        {
            var json = Serializer();
            string line;
            while ((line = output.ReadLine()) != null)
            {
                var reply = json.Deserialize<Reply>(line);
                TaskCompletionSource<Reply> completion;
                if (pending.TryRemove(reply.id, out completion)) completion.TrySetResult(reply);
            }
        }
        finally
        {
            closed = true;
            foreach (var entry in pending)
                entry.Value.TrySetException(new IOException("应用后台任务已结束。"));
        }
    }

    public async Task<Reply> Request(string method, string path, string body)
    {
        int id = Interlocked.Increment(ref sequence);
        var completion = new TaskCompletionSource<Reply>(TaskCreationOptions.RunContinuationsAsynchronously);
        pending[id] = completion;
        try
        {
            await writeLock.WaitAsync().ConfigureAwait(false);
            try
            {
                if (closed) throw new IOException("无法连接应用后台任务。");
                string line = Serializer().Serialize(new { id, method, path, body });
                await input.WriteLineAsync(line).ConfigureAwait(false);
            }
            finally { writeLock.Release(); }
            return await completion.Task.ConfigureAwait(false);
        }
        finally { pending.TryRemove(id, out completion); }
    }

    public void Dispose()
    {
        closed = true;
        job.Dispose(); // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE also covers optional model workers.
        // The Python worker is in a job, so its exit handlers may never run.
        // Only this session's undo and upload cache is temporary.
        try
        {
            if (Directory.Exists(mediaTemp))
            {
                child.WaitForExit(1500);
                Directory.Delete(mediaTemp, true);
            }
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        catch (InvalidOperationException) { }
        child.Dispose();
    }
}
