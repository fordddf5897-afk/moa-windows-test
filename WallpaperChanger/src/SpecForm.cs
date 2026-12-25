using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace WallpaperChanger
{

    // ------------------------------------------------------------------
    // GIF·영상 권장 사양 (나중에 GIF 를 만들 때 참고)
    // ------------------------------------------------------------------
    public class SpecForm : ThemedForm
    {
        public const string Text_ =
            "움직이는 바탕화면 권장 사양\r\n" +
            "\r\n" +
            "■ GIF\r\n" +
            "· 한 장을 화면 가득 (예: 세로 모니터): 가로 640px, 초당 15장, 10초까지 (메모리 약 105MB)\r\n" +
            "· 여러 장 나란히용: 가로 480px, 초당 15장, 10초까지\r\n" +
            "· 메모리 한도: 모니터마다 GIF 전체 160MB. 넘으면 자동으로 작게 줄여서 보관해요.\r\n" +
            "    계산: 가로 × 세로 × 장수 = 바이트  (예: 640 × 1138 × 150장 ≈ 109MB)\r\n" +
            "    한 화면에 GIF가 3개면 하나당 약 53MB까지만 원래 크기로 보관돼요.\r\n" +
            "· 만들 때: 무한 반복, 팔레트 최적화 켜기. 투명 배경은 피하는 게 좋아요.\r\n" +
            "· 초당 장수는 GIF 특성상 10·20·25장이 정확하고, 15장은 실제로 약 14.3장이 돼요 (큰 차이는 없어요).\r\n" +
            "· GIF는 256색이라 피부·하늘처럼 부드러운 색은 줄무늬가 생길 수 있어요. 그럴 땐 영상으로 쓰는 게 나아요.\r\n" +
            "\r\n" +
            "■ 영상 (mp4 · mov · m4v · wmv · mkv)\r\n" +
            "· H.264 형식이 제일 무난해요. HEVC(H.265)는 윈도우의 'HEVC 비디오 확장'이 있어야 재생돼요.\r\n" +
            "  (못 여는 영상은 로그에 이유가 남고, 다음부터 나오지 않아요.)\r\n" +
            "· 크기: 세로 영상이면 720×1280 ~ 1080×1920이면 충분해요. 4K는 CPU를 많이 써요.\r\n" +
            "· 길이는 상관없어요. 장면을 재생할 때 조금씩 읽어서, 길이와 상관없이 영상 하나에 수십 MB만 써요.\r\n" +
            "· 재생할 부분은 '구간 편집'에서 정할 수 있어요. 구간마다 따로 바탕화면 후보가 되고, 원본 파일은 바뀌지 않아요.\r\n" +
            "· 소리는 기본으로 꺼져 있어요. 켜면 그 모니터의 첫 영상 하나만 소리가 나요 (속도를 바꾼 구간은 소리 없음).\r\n" +
            "· 창에 가려지면 영상도 멈춰요. 소리를 켠 영상은 가려져도 계속 재생해요.\r\n" +
            "\r\n" +
            "■ 공통\r\n" +
            "· 'GIF·영상 재생'을 켠 모니터에서만 움직여요. 끄면 GIF는 첫 장면만 쓰고, 영상은 나오지 않아요.\r\n" +
            "· 전환 효과 길이는 0.5초 이상이면 GIF·영상을 미리 풀어 두는 시간으로 충분해요.\r\n";

        public SpecForm()
        {
            Text = "GIF·영상 권장 사양";
            StartPosition = FormStartPosition.CenterParent;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false; MinimizeBox = false;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96F, 96F);
            Font = new Font("맑은 고딕", 9F);
            ClientSize = new Size(700, 470);
            TextBox t = new TextBox();
            t.Multiline = true; t.ReadOnly = true; t.ScrollBars = ScrollBars.Vertical;
            t.BackColor = Color.White;
            t.Location = new Point(12, 12); t.Size = new Size(676, 408);
            t.Text = Text_;
            t.SelectionStart = 0;
            Controls.Add(t);
            Button ok = new Button();
            ok.Text = "닫기"; ok.Location = new Point(588, 430); ok.Size = new Size(100, 30);
            ok.DialogResult = DialogResult.OK;
            Controls.Add(ok);
            AcceptButton = ok; CancelButton = ok;
        }
    }
}
