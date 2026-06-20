# Contributing to GhostTone AI

First off, thank you for considering contributing to GhostTone AI! It's people like you that make this project possible and help democratize voice AI technology.

## Code of Conduct

By participating in this project, you agree to abide by our Code of Conduct: be respectful, inclusive, and constructive.

## How Can I Contribute?

### Reporting Bugs

Before creating bug reports, please check existing issues to avoid duplicates.

**When reporting a bug, include:**
- Your OS and Python version
- Steps to reproduce the issue
- Expected vs actual behavior
- Error messages/logs
- Sample audio file (if relevant, ensure you have rights to share)

### Suggesting Enhancements

We love new ideas! Please open an issue with:
- A clear title and description
- Why this enhancement would be useful
- Possible implementation approach (if you have ideas)

### Pull Requests

1. **Fork the repo** and create your branch from `main`
2. **Install dependencies**: `pip install -r requirements.txt`
3. **Make your changes** with clear, commented code
4. **Test thoroughly** - ensure existing features still work
5. **Update documentation** if you've changed APIs or added features
6. **Submit your PR** with a clear description of changes

## Development Setup

```bash
# Clone your fork
git clone https://github.com/YOUR-USERNAME/ghosttone-ai.git
cd ghosttone-ai

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run the development server
python main.py
```

## Code Style

- Follow PEP 8 for Python code
- Use meaningful variable names
- Add docstrings to functions
- Keep functions focused and small
- Comment complex logic

## Commit Messages

- Use present tense ("Add feature" not "Added feature")
- Use imperative mood ("Move cursor to..." not "Moves cursor to...")
- Limit first line to 72 characters
- Reference issues when relevant

**Examples:**
```
Add multi-language support for Hindi
Fix audio duration display bug in web player
Update README with Docker instructions
```

## Testing

Before submitting:
1. Test with various audio samples (different lengths, formats)
2. Test in different browsers
3. Verify no regressions in existing features

## Documentation

- Update README.md for user-facing changes
- Add inline comments for complex code
- Update CHANGELOG.md with your changes

## Questions?

Feel free to open an issue with the "question" label or start a Discussion.

## Recognition

Contributors will be recognized in our README and release notes!

---

Thank you for helping make voice AI accessible to everyone! 🎙️
