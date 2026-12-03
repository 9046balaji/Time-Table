FROM devlikeapro/waha:noweb-2026.10.1

COPY patch-noweb-session-state.js /tmp/patch-noweb-session-state.js
RUN node /tmp/patch-noweb-session-state.js && rm /tmp/patch-noweb-session-state.js
