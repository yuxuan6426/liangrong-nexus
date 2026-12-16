export interface DownloadChannel {
  id: "tianyi" | "quark" | "github";
  label: string;
  shortLabel: string;
  url: string;
  accessCode?: string;
}

export const DOWNLOAD_CONFIG = {
  productName: "量融智枢",
  subtitle: "量子金融智能决策平台",
  version: "v2.1.0",
  fileName: "QF-Bot-0.1.184-setup.exe",
  fileSize: "262 MB",
  platform: "Windows 10 / 11 (64 位)",
  /** 主推荐下载通道（天翼云盘） */
  downloadUrl: "https://cloud.189.cn/web/share?code=UR7NjiERVv6j",
  accessCode: "f4ve",
  quarkUrl: "https://pan.quark.cn/s/39bca5482162",
  githubDirectUrl:
    "https://github.com/yuxuan6426/liangrong-nexus/releases/download/v2.1.0/QF-Bot-0.1.184-setup.exe",
  repoUrl: "https://github.com/yuxuan6426/liangrong-nexus",
  releasesUrl: "https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.1.0",
  channels: [
    {
      id: "tianyi",
      label: "天翼云盘下载",
      shortLabel: "天翼云盘",
      url: "https://cloud.189.cn/web/share?code=UR7NjiERVv6j",
      accessCode: "f4ve",
    },
    {
      id: "quark",
      label: "夸克网盘下载",
      shortLabel: "夸克网盘",
      url: "https://pan.quark.cn/s/39bca5482162",
    },
    {
      id: "github",
      label: "GitHub 直链下载",
      shortLabel: "GitHub 直链",
      url: "https://github.com/yuxuan6426/liangrong-nexus/releases/download/v2.1.0/QF-Bot-0.1.184-setup.exe",
    },
  ] as DownloadChannel[],
};
