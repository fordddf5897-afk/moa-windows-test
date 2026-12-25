using System;
using System.Collections.Generic;
using System.Drawing;
using System.Runtime.InteropServices;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 그래픽카드 전환 효과 (6.7.0): 효과 창 하나 (LayerWindow 가 가짐)
    //  이전·새 화면을 그래픽카드 그림으로 만들어 두고(움직이는 화면은 칸 장면만 받아 그래픽카드가 늘림),
    //  장면마다 효과 셰이더로 창 표면에 그림. 꾸미기는 그 위 투명한 표면 (바뀐 줄만)
    //  모든 일은 전환 효과 스레드에서 (Prepare 의 CPU 준비만 뒤에서)
    // ------------------------------------------------------------------
    class FxGpuView : IDisposable
    {
        const int DEV_COMMIT = 3, DEV_TARGET = 6, DEV_VISUAL = 7, DEV_SURFACE = 8;
        const int TGT_SETROOT = 3, VIS_INTERP = 11, VIS_CONTENT = 15, VIS_ADD = 16;
        const int SURF_BEGIN = 3, SURF_END = 4;
        static Guid IID_Tex2D = new Guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c");

        class QuoteBake { public Rectangle R; public FxTex Tex; }

        class Side
        {
            public FxTex Tex;             // 화면 그림 (W x H, 효과가 읽음)
            public FxTex Base;            // 투명한 칸 뒤 바탕 (있을 때만)
            public ILiveTiles Tiles;      // 칸 장면으로 받는 움직이는 화면
            public ILiveScreen Screen;    // 그 밖의 움직이는 화면 (CPU 사본으로 받음)
            public byte[] Cpu;
            public LiveTileSet Set = new LiveTileSet();
            public FxTex[] TileTex;
            public readonly List<QuoteBake> Quotes = new List<QuoteBake>();
        }

        class Unit { public Compositor Comp; public Rectangle R; public FxTex MapA, MapB, Dyn; public int DynCap; }

        readonly int W, H;
        readonly IntPtr hwnd;
        IntPtr target, root, fxSurf, fxVis, ovSurf, ovVis, ovBuf, rectBuf;
        readonly Side from = new Side(), to = new Side();
        readonly List<Unit> units = new List<Unit>();
        TileSet tiles;
        IntPtr instBuf, instSrv;
        int instCap;
        readonly float[] cb = new float[28];
        float[] instArr;   // 입자 값을 올릴 때 쓰는 판 (다시 씀)
        List<Rectangle> lastOv = new List<Rectangle>(), nowOv = new List<Rectangle>();
        byte[] zeroRow;
        public string Error = "";
        public bool Failed;

        FxGpuView(IntPtr hwnd, int w, int h) { this.hwnd = hwnd; W = w; H = h; }

        // 효과에 쓸 셰이더를 미리 컴파일 (뒤에서, CPU)
        public static void Warm(string fx)
        {
            string err;
            FxDev.Compile("VSFull", true, out err);
            FxDev.Compile("PSTile", false, out err);
            FxDev.Compile("PS_FxFade", false, out err);
            foreach (string ps in PsOf(fx)) FxDev.Compile("PS_" + ps, false, out err);
            int k = KindOf(fx);
            if (k >= 0) { FxDev.Compile("VSPt", true, out err); FxDev.Compile("PS_" + FxShaders.Particles[k], false, out err); }
        }

        static string[] PsOf(string fx)
        {
            switch (fx)
            {
                case "Slide": case "Cover": case "Reveal": return new[] { "FxShift" };
                case "Heart": case "Star": case "Coin": return new[] { "FxShape" };
                case "Luma": return new[] { "FxLuma", "FxFade" };
                case "Curtain": return new[] { "FxCurtain", "FxCurtainTop" };
                case "Shatter": return new[] { "FxCrack", "FxTo" };
                case "Stars": return new[] { "FxFadeDark" };
                case "Snow": case "Confetti": case "Fireworks": case "Bill": case "Petals": return new[] { "FxFade" };
                default: return new[] { "Fx" + fx };
            }
        }

        static int KindOf(string fx)
        {
            switch (fx)
            {
                case "Snow": return 0;
                case "Stars": case "Fireworks": return 1;
                case "Confetti": return 2;
                case "Petals": return 3;
                case "Bill": return 4;
                case "Dust": return 5;
                case "Shatter": return 6;
            }
            return -1;
        }

        // ---------------- 만들기 ----------------
        public static FxGpuView Create(IntPtr hwnd, int w, int h, byte[] fromPx, byte[] toPx, Compositor comp, TileSet tileSet,
                                       ILiveScreen liveFrom, ILiveScreen liveTo, out string error)
        {
            error = null;
            if (!FxDev.Ensure(out error)) return null;
            FxGpuView v = new FxGpuView(hwnd, w, h);
            try
            {
                if (v.Build(fromPx, toPx, comp, tileSet, liveFrom, liveTo)) return v;
                error = v.Error;
            }
            catch (Exception ex) { error = ex.GetType().Name + ": " + ex.Message; }
            try { v.Dispose(); } catch (Exception) { }
            return null;
        }

        bool Check(int hr, string what)
        {
            if (hr >= 0) return true;
            Failed = true;
            if (Error.Length == 0) Error = what + " 실패 (0x" + hr.ToString("X8") + ")";
            return false;
        }

        bool Fail(string why) { Failed = true; if (Error.Length == 0) Error = why; return false; }

        IntPtr NewVisual()
        {
            IntPtr v;
            IntPtr d = FxDev.DComp;
            return Check(Com.Fn<Com.OutFn>(d, DEV_VISUAL)(d, out v), "CreateVisual") ? v : IntPtr.Zero;
        }

        bool Build(byte[] fromPx, byte[] toPx, Compositor comp, TileSet tileSet, ILiveScreen liveFrom, ILiveScreen liveTo)
        {
            IntPtr d = FxDev.DComp;
            rectBuf = Marshal.AllocHGlobal(16);
            if (!Check(Com.Fn<Com.TargetFn>(d, DEV_TARGET)(d, hwnd, 1, out target), "CreateTargetForHwnd")) return false;
            root = NewVisual();
            fxVis = NewVisual();
            if (root == IntPtr.Zero || fxVis == IntPtr.Zero) return false;
            if (Com.Fn<Com.PtrFn>(root, 3)(root, IntPtr.Zero) >= 0) return Fail("DirectComposition 함수 순서가 예상과 다름");
            if (!Check(Com.Fn<Com.SurfaceFn>(d, DEV_SURFACE)(d, (uint)W, (uint)H, D3D.FmtBGRA8, 3, out fxSurf), "CreateSurface")) return false;
            if (!Check(Com.Fn<Com.PtrFn>(fxVis, VIS_CONTENT)(fxVis, fxSurf), "SetContent")) return false;
            if (!Check(Com.Fn<Com.AddVisualFn>(root, VIS_ADD)(root, fxVis, 0, IntPtr.Zero), "AddVisual")) return false;
            if (!Check(Com.Fn<Com.PtrFn>(target, TGT_SETROOT)(target, root), "SetRoot")) return false;

            // 셰이더 (미리 컴파일해 둔 것)
            string err;
            if (FxDev.Shader("VSFull", true, out err) == IntPtr.Zero) return Fail(err);
            if (FxDev.Shader("PSTile", false, out err) == IntPtr.Zero) return Fail(err);
            if (tileSet != null && FxDev.Shader("PS_FxFade", false, out err) == IntPtr.Zero) return Fail(err);

            // 효과 단위 (화면 하나 또는 칸마다)
            tiles = tileSet;
            if (tileSet != null)
            {
                Compositor[] cs = tileSet.Comps;
                Rectangle[] rs = tileSet.Rects;
                for (int i = 0; i < cs.Length; i++) if (!AddUnit(cs[i], rs[i])) return false;
            }
            else if (!AddUnit(comp, new Rectangle(0, 0, W, H))) return false;

            // 이전·새 화면
            if (!InitSide(from, fromPx, liveFrom) || !InitSide(to, toPx, liveTo)) return false;
            return !Failed;
        }

        bool AddUnit(Compositor c, Rectangle r)
        {
            Unit u = new Unit();
            u.Comp = c;
            u.R = r;
            string err;
            foreach (string ps in PsOf(c.Effect)) if (FxDev.Shader("PS_" + ps, false, out err) == IntPtr.Zero) return Fail(err);
            int k = KindOf(c.Effect);
            if (k >= 0)
            {
                if (FxDev.Shader("VSPt", true, out err) == IntPtr.Zero) return Fail(err);
                if (FxDev.Shader("PS_" + FxShaders.Particles[k], false, out err) == IntPtr.Zero) return Fail(err);
            }
            u.MapA = MapTex(c.GpuMapA());
            u.MapB = MapTex(c.GpuMapB());
            if (Failed) return false;
            units.Add(u);
            return true;
        }

        FxTex MapTex(Compositor.GpuMap m)
        {
            if (m == null) return null;
            int fmt = m.Format == 0 ? D3D.FmtR8 : m.Format == 1 ? D3D.FmtR16 : m.Format == 2 ? D3D.FmtR32F : D3D.FmtBGRA8;
            string err;
            FxTex t = FxTex.Create(m.W, m.H, fmt, false, out err);
            if (t == null) { Fail(err); return null; }
            t.Upload(m.Data, m.W * FxTex.Bpp(fmt), null);
            return t;
        }

        bool InitSide(Side s, byte[] px, ILiveScreen live)
        {
            string err;
            s.Tex = FxTex.Create(W, H, D3D.FmtBGRA8, true, out err);
            if (s.Tex == null) return Fail(err);
            if (px != null) s.Tex.Upload(px, W * 4, null);
            if (live != null)
            {
                s.Tiles = live as ILiveTiles;
                if (s.Tiles == null)
                {
                    s.Screen = live;
                    s.Cpu = px != null ? px : new byte[W * H * 4];
                }
            }
            return true;
        }

        // ---------------- 움직이는 화면 받기 ----------------
        // 바뀐 게 있으면 true
        public bool Pull()
        {
            if (Failed) return false;
            bool a = PullSide(from), b = PullSide(to);
            return a || b;
        }

        bool PullSide(Side s)
        {
            if (s.Tiles != null)
            {
                bool got;
                try { got = s.Tiles.PullTiles(s.Set); }
                catch (Exception) { got = false; }
                if (!got) return false;
                if (s.Set.Base != null)
                {
                    s.Tex.Upload(s.Set.Base, W * 4, null);
                    if (s.Set.HasAlpha)
                    {
                        string err;
                        if (s.Base == null) { s.Base = FxTex.Create(W, H, D3D.FmtBGRA8, false, out err); if (s.Base == null) return Fail(err); }
                        s.Base.Upload(s.Set.Base, W * 4, null);
                    }
                    s.Set.Base = null;
                    foreach (QuoteBake q in s.Quotes) DrawQuote(s, q, q.R);
                }
                foreach (LiveTileFrame f in s.Set.Changed) DrawTile(s, f);
                return true;
            }
            if (s.Screen != null)
            {
                List<Rectangle> changed = new List<Rectangle>();
                bool got;
                try { got = s.Screen.CopyChanged(s.Cpu, W, H, changed); }
                catch (Exception) { got = false; }
                if (!got) return false;
                GCHandle h = GCHandle.Alloc(s.Cpu, GCHandleType.Pinned);
                try
                {
                    long b0 = h.AddrOfPinnedObject().ToInt64();
                    foreach (Rectangle r0 in changed)
                    {
                        Rectangle r = Rectangle.Intersect(r0, new Rectangle(0, 0, W, H));
                        if (r.Width <= 0 || r.Height <= 0) continue;
                        s.Tex.Upload(new IntPtr(b0 + ((long)r.Y * W + r.X) * 4), W * 4, r);
                        foreach (QuoteBake q in s.Quotes) if (q.R.IntersectsWith(r)) DrawQuote(s, q, r);
                    }
                }
                finally { h.Free(); }
                return true;
            }
            return false;
        }

        // 칸 장면 하나를 화면 그림에 (늘리기는 그래픽카드가)
        void DrawTile(Side s, LiveTileFrame f)
        {
            if (f.Dest.Width <= 0 || f.Dest.Height <= 0 || f.Pixels == null) return;
            if (s.TileTex == null || s.TileTex.Length <= f.Index)
            {
                FxTex[] n = new FxTex[Math.Max(f.Index + 1, s.TileTex != null ? s.TileTex.Length : 0)];
                if (s.TileTex != null) Array.Copy(s.TileTex, n, s.TileTex.Length);
                s.TileTex = n;
            }
            FxTex t = s.TileTex[f.Index];
            if (t == null || t.W != f.SrcW || t.H != f.SrcH)
            {
                if (t != null) t.Dispose();
                string err;
                t = FxTex.Create(f.SrcW, f.SrcH, D3D.FmtBGRA8, false, out err);
                if (t == null) { Fail(err); return; }
                s.TileTex[f.Index] = t;
            }
            t.Upload(f.Pixels, f.SrcW * 4, null);
            IntPtr ctx = FxDev.Ctx;
            if (f.Alpha && s.Base != null)
            {
                Com.Box b; b.Left = (uint)f.Dest.X; b.Top = (uint)f.Dest.Y; b.Front = 0; b.Right = (uint)f.Dest.Right; b.Bottom = (uint)f.Dest.Bottom; b.Back = 1;
                Com.Fn<D3D.CopyRegionFn>(ctx, D3D.CopyRegion)(ctx, s.Tex.Tex, 0, (uint)f.Dest.X, (uint)f.Dest.Y, 0, s.Base.Tex, 0, ref b);
            }
            SetCb(0, 0, W, H, 0, 0,
                  f.Full.X, f.Full.Y, f.Src.Width / Math.Max(1f, f.Full.Width), f.Src.Height / Math.Max(1f, f.Full.Height),
                  f.Src.X, f.Src.Y, 1f / f.SrcW, 1f / f.SrcH);
            Target(s.Tex.Rtv, 0, 0, W, H, f.Dest);
            Pass("VSFull", "PSTile", f.Alpha ? FxDev.BlendPremul : FxDev.BlendOpaque, new IntPtr[] { t.Srv, IntPtr.Zero });
            Draw(3);
            foreach (QuoteBake q in s.Quotes) if (q.R.IntersectsWith(f.Dest)) DrawQuote(s, q, f.Dest);
        }

        // 같이 나타나는 글귀 조각을 화면 그림에 (clip 안쪽만)
        void DrawQuote(Side s, QuoteBake q, Rectangle clip)
        {
            Rectangle r = Rectangle.Intersect(q.R, clip);
            if (r.Width <= 0 || r.Height <= 0) return;
            SetCb(0, 0, W, H, 0, 0, q.R.X, q.R.Y, 0, 0, 0, 0, 0, 0);
            Target(s.Tex.Rtv, 0, 0, W, H, r);
            Pass("VSFull", "PSCopy", FxDev.BlendPremul, new IntPtr[] { q.Tex.Srv, IntPtr.Zero });
            Draw(3);
        }

        // "화면 전환과 같이" 글귀를 이 쪽 화면 그림에 넣어 둠 (isTo = 새 화면)
        public void BakeQuotes(bool isTo, OverlayLayer ov, QuoteSprite q)
        {
            if (Failed || ov == null || q == null) return;
            Side s = isTo ? to : from;
            List<KeyValuePair<int, Rectangle>> parts = ov.SyncPlacements(q);
            if (parts.Count == 0) return;
            string err;
            if (FxDev.Shader("PSCopy", false, out err) == IntPtr.Zero) { Fail(err); return; }
            IntPtr tmp = Marshal.AllocHGlobal(new IntPtr((long)W * H * 4));
            try
            {
                foreach (KeyValuePair<int, Rectangle> kv in parts)
                {
                    Rectangle r = Rectangle.Intersect(kv.Value, new Rectangle(0, 0, W, H));
                    if (r.Width <= 0 || r.Height <= 0) continue;
                    ClearRect(tmp, r);
                    try { ov.DrawQuotePart(q, kv.Key, tmp, W * 4, null); } catch (Exception) { continue; }
                    FxTex t = FxTex.Create(r.Width, r.Height, D3D.FmtBGRA8, false, out err);
                    if (t == null) { Fail(err); return; }
                    t.Upload(new IntPtr(tmp.ToInt64() + ((long)r.Y * W + r.X) * 4), W * 4, null);
                    QuoteBake b = new QuoteBake { R = r, Tex = t };
                    s.Quotes.Add(b);
                    DrawQuote(s, b, r);
                }
            }
            finally { Marshal.FreeHGlobal(tmp); }
        }

        void ClearRect(IntPtr buf, Rectangle r)
        {
            int rb = r.Width * 4;
            if (zeroRow == null || zeroRow.Length < rb) zeroRow = new byte[Math.Max(rb, W * 4)];
            long b0 = buf.ToInt64();
            for (int y = r.Y; y < r.Bottom; y++) Marshal.Copy(zeroRow, 0, new IntPtr(b0 + ((long)y * W + r.X) * 4), rb);
        }

        // ---------------- 그리기 공통 ----------------
        void SetCb(float ox, float oy, float sw, float sh, float rx, float ry, float a0, float a1, float a2, float a3, float b0, float b1, float b2, float b3)
        {
            Array.Clear(cb, 0, cb.Length);
            cb[0] = ox; cb[1] = oy; cb[2] = sw; cb[3] = sh; cb[4] = W; cb[5] = H; cb[6] = rx; cb[7] = ry;
            cb[8] = a0; cb[9] = a1; cb[10] = a2; cb[11] = a3; cb[12] = b0; cb[13] = b1; cb[14] = b2; cb[15] = b3;
            UploadCb();
        }

        void UploadCb()
        {
            GCHandle h = GCHandle.Alloc(cb, GCHandleType.Pinned);
            try { IntPtr ctx = FxDev.Ctx; Com.Fn<D3D.UpdateAllFn>(ctx, D3D.Update)(ctx, FxDev.CBuf, 0, IntPtr.Zero, h.AddrOfPinnedObject(), 0, 0); }
            finally { h.Free(); }
        }

        // 그리기 대상 + 뷰포트 + 가위
        void Target(IntPtr rtv, int vx, int vy, int vw, int vh, Rectangle scissor)
        {
            IntPtr ctx = FxDev.Ctx;
            Com.Fn<D3D.SetRTFn>(ctx, D3D.OMSetRT)(ctx, 1, new IntPtr[] { rtv }, IntPtr.Zero);
            Com.Fn<D3D.SetFloatsFn>(ctx, D3D.RSSetViewports)(ctx, 1, new float[] { vx, vy, vw, vh, 0, 1 });
            Com.Fn<D3D.SetIntsFn>(ctx, D3D.RSSetScissor)(ctx, 1, new int[] { scissor.Left, scissor.Top, scissor.Right, scissor.Bottom });
        }

        void Pass(string vs, string ps, IntPtr blend, IntPtr[] srvs)
        {
            IntPtr ctx = FxDev.Ctx;
            string err;
            IntPtr v = FxDev.Shader(vs, true, out err), p = FxDev.Shader(ps, false, out err);
            if (v == IntPtr.Zero || p == IntPtr.Zero) { Fail(err ?? "셰이더 없음"); return; }
            Com.Fn<D3D.SetPtrFn>(ctx, D3D.IASetLayout)(ctx, IntPtr.Zero);
            Com.Fn<D3D.SetIntFn>(ctx, D3D.IASetTopology)(ctx, 4);
            Com.Fn<D3D.SetPtrFn>(ctx, D3D.RSSetState)(ctx, FxDev.Raster);
            Com.Fn<D3D.SetShaderFn>(ctx, D3D.VSSetShader)(ctx, v, IntPtr.Zero, 0);
            Com.Fn<D3D.SetShaderFn>(ctx, D3D.PSSetShader)(ctx, p, IntPtr.Zero, 0);
            IntPtr[] cbs = { FxDev.CBuf };
            Com.Fn<D3D.SetArrFn>(ctx, D3D.VSSetCB)(ctx, 0, 1, cbs);
            Com.Fn<D3D.SetArrFn>(ctx, D3D.PSSetCB)(ctx, 0, 1, cbs);
            Com.Fn<D3D.SetArrFn>(ctx, D3D.PSSetSamplers)(ctx, 0, 1, new IntPtr[] { FxDev.Sampler });
            Com.Fn<D3D.SetArrFn>(ctx, D3D.PSSetSRV)(ctx, 0, (uint)srvs.Length, srvs);
            Com.Fn<D3D.SetBlendFn>(ctx, D3D.OMSetBlend)(ctx, blend, null, 0xFFFFFFFF);
        }

        void Draw(uint count) { if (!Failed) { IntPtr ctx = FxDev.Ctx; Com.Fn<D3D.DrawFn>(ctx, D3D.Draw)(ctx, count, 0); } }

        // ---------------- 장면 ----------------
        // x: 화면 하나 = 부드럽게 바꾼 진행도, 칸마다 = LayerWindow 가 주는 값 그대로 (TileSet.Progress)
        public void Render(double x)
        {
            if (Failed || fxSurf == IntPtr.Zero) return;
            IntPtr tex;
            Com.Pt off;
            if (!Check(Com.Fn<Com.BeginDrawFn>(fxSurf, SURF_BEGIN)(fxSurf, IntPtr.Zero, ref IID_Tex2D, out tex, out off), "BeginDraw")) return;
            IntPtr rtv = IntPtr.Zero;
            try
            {
                IntPtr dev = FxDev.Dev;
                if (!Check(Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateRTV)(dev, tex, IntPtr.Zero, out rtv), "CreateRenderTargetView")) return;
                if (tiles != null)
                {
                    // 칸 사이 틈: 전체를 페이드로 깔아 둠
                    float g = (float)Math.Max(0, Math.Min(1, x));
                    SetCb(0, 0, W, H, off.X, off.Y, g, 0, 0, 0, 0, 0, 0, 0);
                    Target(rtv, off.X, off.Y, W, H, new Rectangle(off.X, off.Y, W, H));
                    Pass("VSFull", "PS_FxFade", FxDev.BlendOpaque, new IntPtr[] { from.Tex.Srv, to.Tex.Srv, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero });
                    Draw(3);
                    for (int i = 0; i < units.Count; i++) DrawUnit(units[i], tiles.Progress(i, x), rtv, off);
                }
                else DrawUnit(units[0], x, rtv, off);
            }
            finally
            {
                Com.Release(ref rtv);
                Com.Release(ref tex);
                IntPtr ctx = FxDev.Ctx;
                Com.Fn<D3D.SetRTFn>(ctx, D3D.OMSetRT)(ctx, 0, null, IntPtr.Zero);
                Check(Com.Fn<Com.HrFn>(fxSurf, SURF_END)(fxSurf), "EndDraw");
            }
        }

        void DrawUnit(Unit u, double p, IntPtr rtv, Com.Pt off)
        {
            Compositor.GpuFrame g = u.Comp.Gpu(p);
            if (g.Dyn != null && g.DynCount > 0)
            {
                if (u.Dyn == null || u.DynCap < g.DynCount)
                {
                    if (u.Dyn != null) u.Dyn.Dispose();
                    string err;
                    u.DynCap = Math.Max(g.DynCount, 64);
                    u.Dyn = FxTex.Create(u.DynCap, 1, D3D.FmtRGBA32F, false, out err);
                    if (u.Dyn == null) { Fail(err); return; }
                }
                u.Dyn.Upload(g.Dyn, g.DynCount * 16, new Rectangle(0, 0, g.DynCount, 1));
            }
            Rectangle r = u.R;
            float[] A = g.A, B = g.B, C = g.C, D = g.D;
            Array.Clear(cb, 0, cb.Length);
            cb[0] = r.X; cb[1] = r.Y; cb[2] = r.Width; cb[3] = r.Height; cb[4] = W; cb[5] = H; cb[6] = off.X + r.X; cb[7] = off.Y + r.Y;
            Array.Copy(A, 0, cb, 8, 4); Array.Copy(B, 0, cb, 12, 4); Array.Copy(C, 0, cb, 16, 4); Array.Copy(D, 0, cb, 20, 4);
            UploadCb();
            Rectangle area = new Rectangle(off.X + r.X, off.Y + r.Y, r.Width, r.Height);
            Target(rtv, area.X, area.Y, area.Width, area.Height, area);
            IntPtr[] srvs = { from.Tex.Srv, to.Tex.Srv, u.MapA != null ? u.MapA.Srv : IntPtr.Zero, u.MapB != null ? u.MapB.Srv : IntPtr.Zero, u.Dyn != null ? u.Dyn.Srv : IntPtr.Zero, IntPtr.Zero };
            Pass("VSFull", "PS_" + g.Ps, FxDev.BlendOpaque, srvs);
            Draw(3);
            if (g.Kinds.Count == 0 || Failed) return;
            // 입자: 같은 종류끼리 이어서 한 번에
            if (!EnsureInst(g.Kinds.Count)) return;
            int nf = g.Inst.Count;
            if (instArr == null || instArr.Length < nf) instArr = new float[Math.Max(nf, instArr == null ? 1024 : instArr.Length * 2)];   // 장면마다 새로 잡지 않음 (6.7.5)
            g.Inst.CopyTo(instArr);
            float[] inst = instArr;
            GCHandle h = GCHandle.Alloc(inst, GCHandleType.Pinned);
            try
            {
                IntPtr ctx = FxDev.Ctx;
                Com.Box b; b.Left = 0; b.Top = 0; b.Front = 0; b.Right = (uint)(nf * 4); b.Bottom = 1; b.Back = 1;
                Com.Fn<Com.UpdateFn>(ctx, D3D.Update)(ctx, instBuf, 0, ref b, h.AddrOfPinnedObject(), 0, 0);
            }
            finally { h.Free(); }
            srvs[5] = instSrv;
            int start = 0;
            while (start < g.Kinds.Count && !Failed)
            {
                int kind = g.Kinds[start], end = start + 1;
                while (end < g.Kinds.Count && g.Kinds[end] == kind) end++;
                cb[24] = start;
                UploadCb();
                Pass("VSPt", "PS_" + FxShaders.Particles[kind], FxShaders.Additive(kind) ? FxDev.BlendAdd : FxDev.BlendOver, srvs);
                IntPtr ctx = FxDev.Ctx;
                Com.Fn<D3D.SetArrFn>(ctx, D3D.VSSetSRV)(ctx, 0, 6, srvs);
                Draw((uint)((end - start) * 6));
                start = end;
            }
        }

        bool EnsureInst(int count)
        {
            if (instBuf != IntPtr.Zero && instCap >= count) return true;
            Com.Release(ref instSrv);
            Com.Release(ref instBuf);
            instCap = Math.Max(count, Math.Max(256, instCap * 2));
            IntPtr dev = FxDev.Dev;
            D3D.BufDesc bd = new D3D.BufDesc();
            bd.ByteWidth = (uint)(instCap * 64); bd.BindFlags = D3D.BindSRV;
            if (!Check(Com.Fn<D3D.CreateBufferFn>(dev, D3D.CreateBuffer)(dev, ref bd, IntPtr.Zero, out instBuf), "입자 버퍼")) return false;
            IntPtr desc = Marshal.AllocHGlobal(24);
            try
            {
                Marshal.WriteInt32(desc, 0, D3D.FmtRGBA32F);
                Marshal.WriteInt32(desc, 4, 1);              // D3D11_SRV_DIMENSION_BUFFER
                Marshal.WriteInt32(desc, 8, 0);
                Marshal.WriteInt32(desc, 12, instCap * 4);
                Marshal.WriteInt32(desc, 16, 0);
                Marshal.WriteInt32(desc, 20, 0);
                return Check(Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateSRV)(dev, instBuf, desc, out instSrv), "입자 버퍼 보기");
            }
            finally { Marshal.FreeHGlobal(desc); }
        }

        // ---------------- 꾸미기 (효과 위 투명한 표면, 바뀐 줄만) ----------------
        public void DrawOverlay(OverlayLayer o, double now, bool quotes)
        {
            if (Failed) return;
            if (ovSurf == IntPtr.Zero)
            {
                if (o == null) return;
                IntPtr d = FxDev.DComp;
                ovBuf = Marshal.AllocHGlobal(new IntPtr((long)W * H * 4));
                ClearRect(ovBuf, new Rectangle(0, 0, W, H));
                ovVis = NewVisual();
                if (ovVis == IntPtr.Zero) return;
                if (!Check(Com.Fn<Com.SurfaceFn>(d, DEV_SURFACE)(d, (uint)W, (uint)H, D3D.FmtBGRA8, 1, out ovSurf), "CreateSurface")) return;
                if (!UploadOv(null)) return;
                Check(Com.Fn<Com.IntFn>(ovVis, VIS_INTERP)(ovVis, 0), "SetBitmapInterpolationMode");
                if (!Check(Com.Fn<Com.PtrFn>(ovVis, VIS_CONTENT)(ovVis, ovSurf), "SetContent")) return;
                if (!Check(Com.Fn<Com.AddVisualFn>(root, VIS_ADD)(root, ovVis, 0, IntPtr.Zero), "AddVisual")) return;
            }
            foreach (Rectangle r in lastOv) { Rectangle c = Rectangle.Intersect(r, new Rectangle(0, 0, W, H)); if (c.Width > 0 && c.Height > 0) ClearRect(ovBuf, c); }
            nowOv.Clear();
            if (o != null)
            {
                try { o.Draw(ovBuf, W * 4, now, nowOv, quotes); }
                catch (Exception) { }
            }
            SendDirty(lastOv, nowOv);
            List<Rectangle> t = lastOv; lastOv = nowOv; nowOv = t;
        }

        bool UploadOv(Rectangle? rect)
        {
            Rectangle r = rect ?? new Rectangle(0, 0, W, H);
            IntPtr rp = IntPtr.Zero;
            if (rect != null)
            {
                Marshal.WriteInt32(rectBuf, 0, r.Left); Marshal.WriteInt32(rectBuf, 4, r.Top);
                Marshal.WriteInt32(rectBuf, 8, r.Right); Marshal.WriteInt32(rectBuf, 12, r.Bottom);
                rp = rectBuf;
            }
            IntPtr tex;
            Com.Pt off;
            if (!Check(Com.Fn<Com.BeginDrawFn>(ovSurf, SURF_BEGIN)(ovSurf, rp, ref IID_Tex2D, out tex, out off), "BeginDraw")) return false;
            try
            {
                Com.Box b; b.Left = (uint)off.X; b.Top = (uint)off.Y; b.Front = 0; b.Right = (uint)(off.X + r.Width); b.Bottom = (uint)(off.Y + r.Height); b.Back = 1;
                IntPtr ctx = FxDev.Ctx;
                Com.Fn<Com.UpdateFn>(ctx, D3D.Update)(ctx, tex, 0, ref b, new IntPtr(ovBuf.ToInt64() + ((long)r.Y * W + r.X) * 4), (uint)(W * 4), 0);
            }
            finally { Com.Release(ref tex); }
            return Check(Com.Fn<Com.HrFn>(ovSurf, SURF_END)(ovSurf), "EndDraw");
        }

        void SendDirty(List<Rectangle> a, List<Rectangle> b)
        {
            const int C = 64;
            int rows = (H + C - 1) / C;
            int[] x0 = new int[rows], x1 = new int[rows];
            for (int i = 0; i < rows; i++) { x0[i] = int.MaxValue; x1[i] = -1; }
            foreach (List<Rectangle> list in new List<Rectangle>[] { a, b })
                foreach (Rectangle r0 in list)
                {
                    Rectangle r = Rectangle.Intersect(r0, new Rectangle(0, 0, W, H));
                    if (r.Width <= 0 || r.Height <= 0) continue;
                    for (int cy = r.Top / C; cy <= (r.Bottom - 1) / C; cy++) { if (r.Left < x0[cy]) x0[cy] = r.Left; if (r.Right > x1[cy]) x1[cy] = r.Right; }
                }
            long area = 0;
            for (int cy = 0; cy < rows; cy++) if (x1[cy] > x0[cy]) area += (long)(x1[cy] - x0[cy]) * C;
            if (area == 0) return;
            if (area * 2 > (long)W * H) { UploadOv(null); return; }
            for (int cy = 0; cy < rows && !Failed; cy++)
            {
                if (x1[cy] <= x0[cy]) continue;
                int y = cy * C;
                UploadOv(new Rectangle(x0[cy], y, x1[cy] - x0[cy], Math.Min(C, H - y)));
            }
        }

        public void Commit() { if (!Failed) Check(Com.Fn<Com.HrFn>(FxDev.DComp, DEV_COMMIT)(FxDev.DComp), "Commit"); }

        // 효과가 끝남: 마지막 장면(창 표면)과 꾸미기만 남기고 재료를 버림
        public void ReleaseMaterials()
        {
            foreach (Unit u in units) { if (u.MapA != null) u.MapA.Dispose(); if (u.MapB != null) u.MapB.Dispose(); if (u.Dyn != null) u.Dyn.Dispose(); u.Comp = null; }
            units.Clear();
            tiles = null;
            foreach (Side s in new[] { from, to })
            {
                if (s.Tex != null) { s.Tex.Dispose(); s.Tex = null; }
                if (s.Base != null) { s.Base.Dispose(); s.Base = null; }
                if (s.TileTex != null) foreach (FxTex t in s.TileTex) if (t != null) t.Dispose();
                s.TileTex = null;
                foreach (QuoteBake q in s.Quotes) q.Tex.Dispose();
                s.Quotes.Clear();
                s.Tiles = null; s.Screen = null; s.Cpu = null; s.Set = new LiveTileSet();
            }
            Com.Release(ref instSrv);
            Com.Release(ref instBuf);
            instCap = 0;
        }

        public void Dispose()
        {
            ReleaseMaterials();
            Com.Release(ref ovVis);
            Com.Release(ref ovSurf);
            Com.Release(ref fxVis);
            Com.Release(ref fxSurf);
            Com.Release(ref root);
            Com.Release(ref target);
            if (FxDev.DComp != IntPtr.Zero) { try { Com.Fn<Com.HrFn>(FxDev.DComp, DEV_COMMIT)(FxDev.DComp); } catch (Exception) { } }
            if (ovBuf != IntPtr.Zero) { Marshal.FreeHGlobal(ovBuf); ovBuf = IntPtr.Zero; }
            if (rectBuf != IntPtr.Zero) { Marshal.FreeHGlobal(rectBuf); rectBuf = IntPtr.Zero; }
        }
    }
}
