# ManyMetaMake

面向 Codex 的本地专辑元数据技能。按发行版本核对曲序、艺人署名和封面，预览逐曲变更，再生成读回核验过的音频副本。

A Codex skill for batch-tagging local music albums. Review release-specific metadata and cover art, then write verified copies without re-encoding the audio.

## 使用方法

克隆仓库，将 [album-metadata-tagging](album-metadata-tagging/) 目录完整复制到 Codex 的技能目录。然后在 Codex 中发起请求。

> 用 $album-metadata-tagging 整理这个专辑目录。按附带曲目表填写曲号和艺人，加入内嵌封面，输出已核验的副本。

脚本支持 MP3、FLAC 和 M4A（AAC 或 ALAC）。也可以直接使用 Python 脚本。依赖、命令和字段说明见 [使用文档](album-metadata-tagging/README.md)，示例数据见 [虚构专辑清单](album-metadata-tagging/assets/example-plan.json)。

本项目采用 [MIT 许可证](LICENSE)。
