PREFIX ?= /usr/local
BINDIR ?= $(PREFIX)/bin

.PHONY: all test install uninstall

all:
	@echo "git-digest is a standalone script; run ./git-digest or 'make install'"

test:
	python3 -m unittest discover -s tests -v

install:
	install -d "$(DESTDIR)$(BINDIR)"
	install -m 755 git-digest "$(DESTDIR)$(BINDIR)/git-digest"

uninstall:
	rm -f "$(DESTDIR)$(BINDIR)/git-digest"
