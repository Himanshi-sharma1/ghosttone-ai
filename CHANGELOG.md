# Changelog

All notable changes to GhostTone AI will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2024-01-15

### Added
- Streaming audio generation - hear results in ~10 seconds instead of waiting for full generation
- Real-time progress indicators during voice synthesis
- Browser-based microphone recording (8-second samples)
- Multi-language support for 17 languages including Hindi, Korean, and Chinese
- EQ post-processing (4.5 kHz boost) for clearer, more natural output
- Drag-and-drop file upload interface
- Modern, responsive web interface with dark theme
- Download generated audio as WAV files

### Changed
- Upgraded to XTTS v2 model for improved voice quality
- Reduced minimum sample requirement from 10s to 6s
- Improved CPU inference performance with optimized threading

### Fixed
- Audio player duration display now shows correct length instead of placeholder value
- Audio scrubber/timeline works correctly after streaming completes

## [1.0.0] - 2024-01-01

### Added
- Initial release
- Basic voice cloning with XTTS v2
- Simple web interface
- WAV/MP3/OGG/FLAC input support
- FastAPI backend

---

## Version History Summary

| Version | Date | Highlights |
|---------|------|------------|
| 2.0.0 | 2024-01-15 | Streaming, multi-language, new UI |
| 1.0.0 | 2024-01-01 | Initial release |
