// 0.9.0: [열기]를 보여 줄 파일 — 보기·듣기만 하는 것. 실제로 막는 것은 Rust(util::is_viewable)이고 목록이 같아야 한다.
const VIEW = new Set(
  (
    "mp4 mkv avi mov wmv webm m4v ts m2ts mts flv mpg mpeg 3gp ogv vob rmvb " +
    "jpg jpeg jfif png gif webp bmp tif tiff heic heif avif dng cr2 cr3 nef arw orf rw2 raf " +
    "mp3 flac wav m4a ogg opus aac wma ape aif aiff " +
    "zip 7z rar tar gz bz2 xz alz egg " +
    "pdf txt log md csv srt smi ass epub"
  ).split(" "),
);

export function isViewable(name: string): boolean {
  const i = name.lastIndexOf(".");
  return i > 0 && VIEW.has(name.slice(i + 1).toLowerCase());
}
