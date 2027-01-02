#
# vm-bhyve Makefile
#

PREFIX?=/usr/local
PYTHON?=/usr/local/bin/python3
PYTHON_TEST?=python3
BINDIR=$(DESTDIR)$(PREFIX)/sbin
APPDIR=$(DESTDIR)$(PREFIX)/bin
EXAMPLESDIR=$(DESTDIR)$(PREFIX)/share/examples/vm-bhyve
LIBDIR=$(DESTDIR)$(PREFIX)/lib/vm-bhyve
LIBEXECDIR=$(DESTDIR)$(PREFIX)/libexec
MANDIR=$(DESTDIR)$(PREFIX)/man/man8
RCDIR=$(DESTDIR)$(PREFIX)/etc/rc.d
DESKTOPDIR=$(DESTDIR)$(PREFIX)/share/applications
AUTOSTARTDIR=$(DESTDIR)$(PREFIX)/etc/xdg/autostart
ICONDIR=$(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps
POLICYDIR=$(DESTDIR)$(PREFIX)/share/polkit-1/actions
RULESDIR=$(DESTDIR)$(PREFIX)/share/polkit-1/rules.d
DBUSSERVICES=$(DESTDIR)$(PREFIX)/share/dbus-1/services
PLASMOIDDIR=$(DESTDIR)$(PREFIX)/share/plasma/plasmoids/org.freebsd.vmbhyve

CP=/bin/cp
INSTALL=/usr/bin/install
LN=/bin/ln
MKDIR=/bin/mkdir

PROG=vm
MAN=$(PROG).8

install: install-core install-ui

vm-lockfd: src/vm-lockfd.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ src/vm-lockfd.c

vm-waitchange: src/vm-waitchange.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ src/vm-waitchange.c

install-core: vm-lockfd vm-waitchange
	$(MKDIR) -p "$(BINDIR)" "$(LIBDIR)" "$(LIBDIR)/os"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed -e 's|/usr/local/lib/vm-bhyve|$(PREFIX)/lib/vm-bhyve|g' $(PROG) > "$$tmp" && \
	    $(INSTALL) -m 544 "$$tmp" "$(BINDIR)/$(PROG)"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed 's|/usr/local/sbin/vm|$(PREFIX)/sbin/vm|g' src/vm-bhyve-inventory > "$$tmp" && \
	    $(INSTALL) -m 555 "$$tmp" "$(BINDIR)/vm-bhyve-inventory"
	$(INSTALL) lib/* "$(LIBDIR)/"
	$(INSTALL) -m 555 vm-lockfd "$(LIBDIR)/vm-lockfd"
	$(INSTALL) -m 555 vm-waitchange "$(LIBDIR)/vm-waitchange"
	$(INSTALL) os/* "$(LIBDIR)/os/"

	$(MKDIR) -p "$(EXAMPLESDIR)"
	$(INSTALL) sample-templates/* "$(EXAMPLESDIR)/"

	$(MKDIR) -p "$(RCDIR)"
	@set -e; tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    for script in rc.d/*; do \
	        sed 's|/usr/local/sbin/|$(PREFIX)/sbin/|g' "$$script" > "$$tmp"; \
	        $(INSTALL) -m 555 "$$tmp" "$(RCDIR)/$${script##*/}"; \
	    done

	$(MKDIR) -p "$(MANDIR)"
	gzip -c $(MAN) > "$(MANDIR)/$(MAN).gz"
	$(LN) -sf "$(MAN).gz" "$(MANDIR)/vm-bhyve.8.gz"

install-ui:
	$(MKDIR) -p "$(LIBDIR)" "$(LIBEXECDIR)" "$(APPDIR)" "$(DESKTOPDIR)" "$(AUTOSTARTDIR)" "$(ICONDIR)" "$(POLICYDIR)" "$(RULESDIR)" "$(DBUSSERVICES)" "$(PLASMOIDDIR)/contents/ui"
	$(INSTALL) -m 444 ui/plasma_window.py ui/plasma_integration.py "$(LIBDIR)/"
	$(INSTALL) -m 444 ui/plasmoid/metadata.json "$(PLASMOIDDIR)/"
	$(INSTALL) -m 444 ui/plasmoid/contents/ui/main.qml "$(PLASMOIDDIR)/contents/ui/"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed 's|@PREFIX@|$(PREFIX)|g' ui/org.vm_bhyve.Plasma.service > "$$tmp" && \
	    $(INSTALL) -m 444 "$$tmp" "$(DBUSSERVICES)/org.vm_bhyve.Plasma.service"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed -e 's|/usr/local/sbin/vm|$(PREFIX)/sbin/vm|g' \
	        -e 's|/usr/local/libexec/vm-bhyve-plasma-helper|$(PREFIX)/libexec/vm-bhyve-plasma-helper|g' \
	        ui/vm_bhyve_plasma.py > "$$tmp" && \
	    $(INSTALL) -m 444 "$$tmp" "$(LIBDIR)/vm_bhyve_plasma.py"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed -e 's|@LIBDIR@|$(PREFIX)/lib/vm-bhyve|g' \
	        -e 's|@PYTHON@|$(PYTHON)|g' ui/vm-bhyve-plasma > "$$tmp" && \
	    $(INSTALL) -m 555 "$$tmp" "$(APPDIR)/vm-bhyve-plasma"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed -e 's|/usr/local/sbin/vm|$(PREFIX)/sbin/vm|g' \
	        -e 's|/usr/local/bin/python3|$(PYTHON)|g' \
	        ui/vm-bhyve-plasma-helper > "$$tmp" && \
	    $(INSTALL) -m 555 "$$tmp" "$(LIBEXECDIR)/vm-bhyve-plasma-helper"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed -e 's|/usr/local/libexec/vm-bhyve-plasma-helper|$(PREFIX)/libexec/vm-bhyve-plasma-helper|g' \
	        ui/org.vm-bhyve.plasma.policy > "$$tmp" && \
	    $(INSTALL) -m 444 "$$tmp" "$(POLICYDIR)/org.vm-bhyve.plasma.policy"
	$(INSTALL) -m 444 ui/50-vm-bhyve-plasma.rules "$(RULESDIR)/"
	@tmp=$$(mktemp); trap 'rm -f "$$tmp"' 0 1 2 15; \
	    sed 's|^Exec=vm-bhyve-plasma|Exec="$(PREFIX)/bin/vm-bhyve-plasma"|' ui/vm-bhyve.desktop > "$$tmp" && \
	    $(INSTALL) -m 444 "$$tmp" "$(DESKTOPDIR)/vm-bhyve.desktop" && \
	    sed 's|^Exec=vm-bhyve-plasma|Exec="$(PREFIX)/bin/vm-bhyve-plasma"|' ui/vm-bhyve-tray.desktop > "$$tmp" && \
	    $(INSTALL) -m 444 "$$tmp" "$(AUTOSTARTDIR)/vm-bhyve-tray.desktop"
	$(INSTALL) -m 444 ui/vm-bhyve.svg "$(ICONDIR)/vm-bhyve.svg"

vmdir:
	@if [ -z "${PATH}" ]; then \
		echo "Usage: make vmdir PATH=/path"; \
	else \
		${MKDIR} -p "${PATH}/.templates"; \
		${MKDIR} -p "${PATH}/.iso"; \
		${MKDIR} -p "${PATH}/.config"; \
		${CP} sample-templates/* "${PATH}/.templates/"; \
	fi;

.MAIN: clean
clean:
	rm -f vm-lockfd vm-waitchange

test: test-shell test-ui test-docs
	$(PYTHON_TEST) -B tests/migration-lab/test_boot.py

test-shell: vm-lockfd vm-waitchange
	@set -e; case $$(uname -s) in FreeBSD|MidnightBSD) shell=sh ;; *) shell=bash ;; esac; \
	for script in vm lib/* rc.d/* ui/vm-bhyve-plasma src/vm-bhyve-inventory; do "$$shell" -n "$$script"; done; \
	export LIB="$$(pwd)"; \
	for script in tests/*.sh; do \
	    case "$$script" in tests/freebsd-integration.sh) continue ;; tests/native.sh|tests/workstation-native.sh) "$$shell" "$$script" ;; *) bash "$$script" ;; esac; \
	done

test-freebsd:
	sh tests/freebsd-integration.sh

test-ui:
	PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen $(PYTHON_TEST) tests/plasma-ui.py
	@if command -v dbus-run-session >/dev/null 2>&1; then \
	    dbus-run-session -- env PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen $(PYTHON_TEST) tests/plasma-session.py; \
	else echo 'plasma-session: skipped (no dbus-run-session)'; fi

test-docs:
	$(PYTHON_TEST) tests/documentation.py

.PHONY: install install-core install-ui clean vmdir test test-shell test-ui test-docs test-freebsd
