#
# vm-bhyve Makefile
#

PREFIX?=/usr/local
BINDIR=$(DESTDIR)$(PREFIX)/sbin
APPDIR=$(DESTDIR)$(PREFIX)/bin
EXAMPLESDIR=$(DESTDIR)${PREFIX}/share/examples/vm-bhyve
LIBDIR=$(DESTDIR)$(PREFIX)/lib/vm-bhyve
MANDIR=$(DESTDIR)$(PREFIX)/man/man8
RCDIR=$(DESTDIR)$(PREFIX)/etc/rc.d
DESKTOPDIR=$(DESTDIR)$(PREFIX)/share/applications
AUTOSTARTDIR=$(DESTDIR)$(PREFIX)/etc/xdg/autostart
ICONDIR=$(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps

CP=/bin/cp
INSTALL=/usr/bin/install
LN=/bin/ln
MKDIR=/bin/mkdir

PROG=vm
MAN=$(PROG).8

install:
	$(MKDIR) -p $(BINDIR)
	$(INSTALL) -m 544 $(PROG) $(BINDIR)/
	sed -i '' -e 's|/usr/local/lib/vm-bhyve|$(LIBDIR)|g' $(BINDIR)/$(PROG)

	$(MKDIR) -p $(LIBDIR)
	$(INSTALL) lib/* $(LIBDIR)/
	$(MKDIR) -p $(LIBDIR)/os
	$(INSTALL) os/* $(LIBDIR)/os/

	$(MKDIR) -p $(EXAMPLESDIR)
	$(INSTALL) sample-templates/* $(EXAMPLESDIR)/

	$(MKDIR) -p $(RCDIR)
	$(INSTALL) -m 555 rc.d/* $(RCDIR)/

	$(MKDIR) -p $(MANDIR)
	gzip -fk $(MAN)
	$(INSTALL) $(MAN).gz $(MANDIR)/
	rm -f -- $(MAN).gz
	$(LN) -sf $(MANDIR)/$(MAN).gz $(MANDIR)/vm-bhyve.8.gz

	$(MKDIR) -p $(APPDIR) $(DESKTOPDIR) $(AUTOSTARTDIR) $(ICONDIR)
	$(INSTALL) -m 444 ui/vm_bhyve_plasma.py ui/plasma_window.py $(LIBDIR)/
	$(INSTALL) -m 555 ui/vm-bhyve-plasma $(APPDIR)/vm-bhyve-plasma
	sed -i '' -e 's|@LIBDIR@|$(PREFIX)/lib/vm-bhyve|g' $(APPDIR)/vm-bhyve-plasma
	$(INSTALL) -m 444 ui/vm-bhyve.desktop $(DESKTOPDIR)/vm-bhyve.desktop
	$(INSTALL) -m 444 ui/vm-bhyve-tray.desktop $(AUTOSTARTDIR)/vm-bhyve-tray.desktop
	$(INSTALL) -m 444 ui/vm-bhyve.svg $(ICONDIR)/vm-bhyve.svg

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
clean: ;
