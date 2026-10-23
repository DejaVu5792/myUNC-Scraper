# Install all completions
install: install-completions

# Install bash completions
install-completions-bash:
    #!/usr/bin/env bash
    echo "This will copy bash completions to ~/.local/share/bash-completion/completions/myunc-scraper."
    read -p "Proceed? [y/N] " ans
    if [[ "$ans" =~ ^[Yy]$ ]]; then
        echo "Installing bash completions..."
        mkdir -p ~/.local/share/bash-completion/completions
        cp completions/myunc-scraper.bash ~/.local/share/bash-completion/completions/myunc-scraper
        echo "Bash completions installed. You may need to restart your shell."
    else
        echo "Skipped bash completions installation."
    fi

# Install fish completions
install-completions-fish:
    #!/usr/bin/env bash
    echo "This will copy fish completions to ~/.config/fish/completions/myunc-scraper.fish."
    read -p "Proceed? [y/N] " ans
    if [[ "$ans" =~ ^[Yy]$ ]]; then
        echo "Installing fish completions..."
        mkdir -p ~/.config/fish/completions
        cp completions/myunc-scraper.fish ~/.config/fish/completions/myunc-scraper.fish
        echo "Fish completions installed. You may need to restart your shell."
    else
        echo "Skipped fish completions installation."
    fi

# Install all completions
install-completions: install-completions-bash install-completions-fish

# Generate bash completions
generate-completions-bash:
    mkdir -p completions
    uv run register-python-argcomplete --shell bash myunc-scraper > completions/myunc-scraper.bash
    @echo "Bash completions generated in completions/ directory."

# Generate fish completions
generate-completions-fish:
    mkdir -p completions
    uv run register-python-argcomplete --shell fish myunc-scraper > completions/myunc-scraper.fish
    @echo "Fish completions generated in completions/ directory."

# Generate all completions
generate-completions: generate-completions-bash generate-completions-fish
