window.DiscordCapture = {
    findScroller: function (selector) {
        let el = document.querySelector(selector);
        while (el) {
            const style = window.getComputedStyle(el);
            if ((style.overflowY === 'scroll' || style.overflowY === 'auto') && el.scrollHeight > el.clientHeight) {
                el.setAttribute('data-capture-scroller', 'true');
                return true;
            }
            el = el.parentElement;
            if (!el || el.tagName === 'BODY') break;
        }
        return false;
    },

    getTopMessageId: function (selector) {
        const el = document.querySelector(selector);
        return el ? el.id : null;
    },

    isMessageVisible: function (id) {
        return document.getElementById(id) !== null;
    },

    scrollToMessage: function (id) {
        const el = document.getElementById(id);
        if (el) el.scrollIntoView({ block: "start" });
    },

    calculateNextScrollTop: function (scrollerSelector, messageSelector) {
        const scroller = document.querySelector(scrollerSelector);
        if (!scroller) return null;

        const messages = document.querySelectorAll(messageSelector);
        const scrollerRect = scroller.getBoundingClientRect();

        for (let i = messages.length - 1; i >= 0; i--) {
            const msg = messages[i];
            const rect = msg.getBoundingClientRect();

            // 메시지가 뷰포트 하단 경계에 걸쳐있거나 보이는지 확인
            if (rect.top < (scrollerRect.bottom - 5) && rect.bottom > (scrollerRect.top + 5)) {
                return msg.offsetTop;
            }
        }
        return null;
    },

    extractMessages: function (messageSelector, contentSelectorPrefix) {
        const results = [];
        document.querySelectorAll(messageSelector).forEach(el => {
            const msgId = el.id;
            const header = el.querySelector('h3');
            let author = "";
            let timestamp = "";

            if (header) {
                const u = header.querySelector('span[class*="username"]');
                if (u) author = u.innerText;
                const t = header.querySelector('time');
                if (t) timestamp = t.getAttribute('datetime') || t.innerText;
            }

            // contentSelectorPrefix (e.g., "message-content-")
            // id^=... selector is used inside python usually, but here we can use querySelector
            // Assuming contentSelectorPrefix is passed as "li[id^='message-content-']" or similar logic
            // But the original logic was el.querySelector('[id^="message-content-"]')

            const contentEl = el.querySelector(`[id^="${contentSelectorPrefix}"]`);
            let content = contentEl ? contentEl.innerText : "";

            if (!content) {
                if (el.querySelector('img')) content += "[Image Attachment]";
                if (el.querySelector('video')) content += "[Video Attachment]";
            }

            results.push({
                id: msgId,
                author: author,
                timestamp: timestamp,
                content: content
            });
        });
        return results;
    },

    getChannelName: function () {
        const h1 = document.querySelector('h1');
        return h1 ? h1.innerText : document.title;
    }
};
