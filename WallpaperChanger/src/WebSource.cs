using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace WallpaperChanger
{
    // 인터넷 주소에서 사진 가져오기
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // ------------------------------------------------------------------
    // 인터넷 주소에서 사진 가져오기
    //  1) 사진 파일 주소            http://nas/photo/a.jpg
    //  2) 열 때마다 다른 사진 주소  http://.../random
    //  3) 사진 주소 목록 (한 줄에 하나) http://nas/list.txt
    //  4) 사진 링크가 있는 페이지   http://nas/photos/  (웹 서버의 폴더 목록 등)
    // ------------------------------------------------------------------
    public enum WebKind { Image, List, Offline }

    public class WebPool
    {
        public WebKind Kind;
        public List<string> Items = new List<string>();
        public DateTime Fetched;
        public string Note;
        public string Error;
    }

    public static class WebSource
    {
        const int MaxBytes = 60 * 1024 * 1024;
        static readonly object gate = new object();
        static readonly Random rng = new Random();
        static readonly Dictionary<string, WebPool> pools = new Dictionary<string, WebPool>();
        static readonly Dictionary<string, string[]> validators = new Dictionary<string, string[]>();   // 주소 -> ETag, Last-Modified, 파일
        static readonly Dictionary<string, string> fresh = new Dictionary<string, string>();          // 방금 받아 둔 파일
        static readonly string[] ImageExts = { ".jpg", ".jpeg", ".png", ".bmp", ".gif" };

        public class ProbeResult
        {
            public bool Ok;
            public string Message = "";
        }

        public static bool IsWebUrl(string url)
        {
            Uri u;
            return Uri.TryCreate((url ?? "").Trim(), UriKind.Absolute, out u) &&
                   (u.Scheme == Uri.UriSchemeHttp || u.Scheme == Uri.UriSchemeHttps);
        }

        public static string Hash(string s)
        {
            return Hash(Encoding.UTF8.GetBytes(s ?? ""));
        }

        static string Hash(byte[] data)
        {
            using (SHA1 sha = SHA1.Create())
                return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").Substring(0, 16).ToLowerInvariant();
        }

        static string Prefix(string source) { return "u" + Hash(source.Trim()) + "_"; }

        // 이 주소에서 받아 둔 사진들 (연결이 안 될 때, 미리보기에 씀)
        public static List<string> CachedFiles(string source)
        {
            List<string> r = new List<string>();
            if (string.IsNullOrEmpty(source) || !Directory.Exists(AppInfo.WebDir)) return r;
            try
            {
                foreach (string f in Directory.GetFiles(AppInfo.WebDir, Prefix(source) + "*"))
                    if (Photos.IsImage(f)) r.Add(f);
            }
            catch (Exception) { }
            r.Sort(StringComparer.OrdinalIgnoreCase);
            return r;
        }

        public static WebPool GetPool(string source)
        {
            source = source.Trim();
            WebPool cached;
            lock (gate) pools.TryGetValue(source, out cached);
            if (cached != null && (cached.Kind == WebKind.Image || (DateTime.UtcNow - cached.Fetched).TotalMinutes < 10))
                return cached;
            try
            {
                string type, etag, lastMod;
                byte[] data = Fetch(source, null, null, out type, out etag, out lastMod);
                WebPool p = new WebPool();
                p.Fetched = DateTime.UtcNow;
                string ext = ImageExt(data);
                if (ext != null)
                {
                    p.Kind = WebKind.Image;
                    p.Items.Add(source);
                    string file = SaveContent(source, data, ext);
                    lock (gate) { validators[source] = new string[] { etag, lastMod, file }; fresh[source] = file; }
                }
                else
                {
                    p.Kind = WebKind.List;
                    p.Items = ParseLinks(DecodeText(data, type), source);
                }
                lock (gate) pools[source] = p;
                return p;
            }
            catch (Exception ex)
            {
                if (cached != null)
                {
                    WebPool stale = new WebPool();
                    stale.Kind = cached.Kind;
                    stale.Items = cached.Items;
                    stale.Fetched = cached.Fetched;
                    stale.Note = "주소에 연결하지 못해 지난번 목록을 써요 (" + ex.Message + ")";
                    return stale;
                }
                WebPool off = new WebPool();
                off.Kind = WebKind.Offline;
                off.Items = CachedFiles(source);
                off.Fetched = DateTime.UtcNow;
                off.Error = ex.Message;
                off.Note = "주소에 연결하지 못해 받아 둔 사진 " + off.Items.Count + "장으로 보여 줘요 (" + ex.Message + ")";
                return off;
            }
        }

        // 사진 주소 하나: 바뀌었을 때만 새로 받음(304), 매번 다른 사진을 주는 주소면 매번 새 사진
        public static string FetchDirect(string source)
        {
            source = source.Trim();
            string[] v;
            string f;
            lock (gate)
            {
                if (fresh.TryGetValue(source, out f))
                {
                    fresh.Remove(source);
                    if (File.Exists(f)) return f;
                }
                validators.TryGetValue(source, out v);
            }
            try
            {
                bool have = v != null && File.Exists(v[2]);
                string type, etag, lastMod;
                byte[] data = Fetch(source, have ? v[0] : null, have ? v[1] : null, out type, out etag, out lastMod);
                if (data == null) { Touch(v[2]); return v[2]; }   // 바뀐 게 없음
                string ext = ImageExt(data);
                if (ext == null) throw new Exception("주소가 사진이 아닌 내용을 보냈어요");
                string file = SaveContent(source, data, ext);
                lock (gate) validators[source] = new string[] { etag, lastMod, file };
                return file;
            }
            catch (Exception ex)
            {
                List<string> cachedFiles = CachedFiles(source);
                if (cachedFiles.Count == 0) throw new Exception("주소에서 사진을 받지 못했어요: " + ex.Message);
                Log.Write("주소에 연결하지 못해 받아 둔 사진을 써요: " + ex.Message);
                lock (gate) return cachedFiles[rng.Next(cachedFiles.Count)];
            }
        }

        public static string CachedItem(string source, string item)
        {
            if (!Directory.Exists(AppInfo.WebDir)) return null;
            try
            {
                string[] found = Directory.GetFiles(AppInfo.WebDir, Prefix(source) + "i" + Hash(item) + ".*");
                if (found.Length > 0) { Touch(found[0]); return found[0]; }
            }
            catch (Exception) { }
            return null;
        }

        // 목록/페이지 안의 사진 한 장 받기 (한 번 받은 건 다시 안 받음). 실패하면 null
        public static string DownloadItem(string source, string item)
        {
            string have = CachedItem(source, item);
            if (have != null) return have;
            try
            {
                string type, etag, lastMod;
                byte[] data = Fetch(item, null, null, out type, out etag, out lastMod);
                string ext = ImageExt(data);
                if (ext == null) return null;
                string file = Path.Combine(AppInfo.WebDir, Prefix(source) + "i" + Hash(item) + ext);
                WriteAtomic(file, data);
                return file;
            }
            catch (Exception ex)
            {
                Log.Write("사진을 받지 못했어요: " + item + " (" + ex.Message + ")");
                return null;
            }
        }

        // 설정 창의 '주소 확인'
        public static ProbeResult Probe(string source, int samples)
        {
            ProbeResult r = new ProbeResult();
            if (!IsWebUrl(source))
            {
                r.Message = "http:// 또는 https:// 로 시작하는 주소를 입력해 주세요.";
                return r;
            }
            source = source.Trim();
            lock (gate) pools.Remove(source);
            WebPool p = GetPool(source);
            if (p.Kind == WebKind.Offline)
            {
                r.Message = "주소를 열지 못했어요: " + p.Error;
                return r;
            }
            if (p.Kind == WebKind.Image)
            {
                r.Ok = true;
                r.Message = "사진 주소예요. 바꿀 때마다 이 주소를 확인하고, 사진이 바뀌었으면 새로 받아요.";
                return r;
            }
            if (p.Items.Count == 0)
            {
                r.Message = "이 주소에서 사진 링크를 찾지 못했어요. 로그인이 필요한 페이지나 스크립트로 그리는 페이지는 읽을 수 없어요.";
                return r;
            }
            List<string> shuffled = new List<string>(p.Items);
            lock (gate)
            {
                for (int i = shuffled.Count - 1; i > 0; i--) { int j = rng.Next(i + 1); string t = shuffled[i]; shuffled[i] = shuffled[j]; shuffled[j] = t; }
            }
            int got = 0;
            foreach (string item in shuffled)
            {
                if (got >= samples) break;
                if (DownloadItem(source, item) != null) got++;
            }
            r.Ok = got > 0;
            r.Message = got > 0
                ? "사진 " + p.Items.Count + "장을 찾았어요. (미리보기용으로 " + got + "장 받음)"
                : "사진 링크 " + p.Items.Count + "개를 찾았지만 받지 못했어요. 기록을 확인해 주세요.";
            return r;
        }

        public static List<string> ParseLinks(string text, string baseUrl)
        {
            List<string> result = new List<string>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            Uri baseUri = new Uri(baseUrl);
            if (text.IndexOf('<') >= 0)
            {
                foreach (Match m in Regex.Matches(text, "(?:href|src|data-src)\\s*=\\s*[\"']([^\"'#]+)[\"']", RegexOptions.IgnoreCase))
                {
                    Uri u;
                    if (!Uri.TryCreate(baseUri, WebUtility.HtmlDecode(m.Groups[1].Value.Trim()), out u)) continue;
                    if (u.Scheme != Uri.UriSchemeHttp && u.Scheme != Uri.UriSchemeHttps) continue;
                    if (!HasImageExt(u)) continue;
                    if (seen.Add(u.AbsoluteUri)) result.Add(u.AbsoluteUri);
                }
            }
            else
            {
                foreach (string line in text.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string t = line.Trim();
                    if (t.Length == 0 || t[0] == '#' || t[0] == ';') continue;
                    Uri u;
                    if (!Uri.TryCreate(baseUri, t, out u)) continue;
                    if (u.Scheme != Uri.UriSchemeHttp && u.Scheme != Uri.UriSchemeHttps) continue;
                    if (seen.Add(u.AbsoluteUri)) result.Add(u.AbsoluteUri);
                }
            }
            return result;
        }

        static bool HasImageExt(Uri u)
        {
            string ext = Path.GetExtension(Uri.UnescapeDataString(u.AbsolutePath)).ToLowerInvariant();
            return Array.IndexOf(ImageExts, ext) >= 0;
        }

        static string ImageExt(byte[] d)
        {
            if (d == null || d.Length < 8) return null;
            if (d[0] == 0xFF && d[1] == 0xD8 && d[2] == 0xFF) return ".jpg";
            if (d[0] == 0x89 && d[1] == 0x50 && d[2] == 0x4E && d[3] == 0x47) return ".png";
            if (d[0] == 0x47 && d[1] == 0x49 && d[2] == 0x46 && d[3] == 0x38) return ".gif";
            if (d[0] == 0x42 && d[1] == 0x4D) return ".bmp";
            return null;
        }

        static string DecodeText(byte[] data, string contentType)
        {
            Encoding enc = Encoding.UTF8;
            if (!string.IsNullOrEmpty(contentType))
            {
                Match m = Regex.Match(contentType, "charset=([\\w\\-]+)", RegexOptions.IgnoreCase);
                if (m.Success) { try { enc = Encoding.GetEncoding(m.Groups[1].Value); } catch (Exception) { } }
            }
            return enc.GetString(data);
        }

        static string SaveContent(string source, byte[] data, string ext)
        {
            string file = Path.Combine(AppInfo.WebDir, Prefix(source) + "c" + Hash(data) + ext);
            if (File.Exists(file)) Touch(file); else WriteAtomic(file, data);
            return file;
        }

        static void WriteAtomic(string file, byte[] data)
        {
            Directory.CreateDirectory(AppInfo.WebDir);
            string tmp = file + "." + Guid.NewGuid().ToString("N") + ".part";
            File.WriteAllBytes(tmp, data);
            try { if (!File.Exists(file)) File.Move(tmp, file); }
            finally { if (File.Exists(tmp)) File.Delete(tmp); }
        }

        static void Touch(string file)
        {
            try { File.SetLastWriteTimeUtc(file, DateTime.UtcNow); } catch (Exception) { }
        }

        // 304(바뀐 것 없음)이면 null
        static byte[] Fetch(string url, string etag, string lastModified, out string contentType, out string newEtag, out string newLastModified)
        {
            ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072;   // TLS 1.2
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
            req.UserAgent = "WallpaperChanger/4.2 (Windows)";
            req.Timeout = 20000;
            req.ReadWriteTimeout = 30000;
            req.AllowAutoRedirect = true;
            req.AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate;
            if (!string.IsNullOrEmpty(etag)) req.Headers[HttpRequestHeader.IfNoneMatch] = etag;
            DateTime since;
            if (!string.IsNullOrEmpty(lastModified) && DateTime.TryParse(lastModified, CultureInfo.InvariantCulture, DateTimeStyles.None, out since))
                req.IfModifiedSince = since;
            contentType = null;
            newEtag = etag;
            newLastModified = lastModified;
            try
            {
                using (HttpWebResponse res = (HttpWebResponse)req.GetResponse())
                {
                    if (res.StatusCode == HttpStatusCode.NotModified) return null;
                    contentType = res.ContentType;
                    newEtag = res.Headers[HttpResponseHeader.ETag];
                    newLastModified = res.Headers[HttpResponseHeader.LastModified];
                    if (res.ContentLength > MaxBytes) throw new Exception("파일이 너무 커요 (" + (res.ContentLength / 1024 / 1024) + "MB)");
                    using (Stream s = res.GetResponseStream())
                    using (MemoryStream ms = new MemoryStream())
                    {
                        byte[] buf = new byte[81920];
                        int n;
                        while ((n = s.Read(buf, 0, buf.Length)) > 0)
                        {
                            ms.Write(buf, 0, n);
                            if (ms.Length > MaxBytes) throw new Exception("파일이 너무 커요");
                        }
                        return ms.ToArray();
                    }
                }
            }
            catch (WebException ex)
            {
                HttpWebResponse r = ex.Response as HttpWebResponse;
                if (r != null)
                {
                    HttpStatusCode code = r.StatusCode;
                    r.Close();
                    if (code == HttpStatusCode.NotModified) return null;
                    if (code == HttpStatusCode.Unauthorized || code == HttpStatusCode.Forbidden)
                        throw new Exception("로그인이 필요한 주소예요 (" + (int)code + ")");
                    throw new Exception("서버 응답 " + (int)code);
                }
                throw new Exception(ex.Message);
            }
        }
    }
}
