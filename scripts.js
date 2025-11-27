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

    getTopMessageId: function (scrollerSelector, messageSelector) {
        const scroller = document.querySelector(scrollerSelector);
        if (!scroller) return null;

        const messages = document.querySelectorAll(messageSelector);
        const scrollerRect = scroller.getBoundingClientRect();
        // 약간의 오차(5px)를 두어 상단에 걸친 메시지를 감지
        const topThreshold = scrollerRect.top + 5;

        for (let i = 0; i < messages.length; i++) {
            const rect = messages[i].getBoundingClientRect();
            // 메시지의 하단이 스크롤러 상단보다 아래에 있다면, 
            // 이 메시지가 현재 화면의 맨 위에 보이거나 걸쳐있는 첫 번째 메시지입니다.
            if (rect.bottom > topThreshold) {
                return messages[i].id;
            }
        }
        return null;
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

    calculatePreviousScrollTop: function (scrollerSelector, messageSelector, overlap) {
        const scroller = document.querySelector(scrollerSelector);
        if (!scroller) return null;

        const messages = document.querySelectorAll(messageSelector);
        const scrollerRect = scroller.getBoundingClientRect();
        const topThreshold = scrollerRect.top + 5;

        // 현재 뷰포트의 최상단에 걸쳐있는 메시지 찾기
        let topMsg = null;
        for (let i = 0; i < messages.length; i++) {
            const rect = messages[i].getBoundingClientRect();
            if (rect.bottom > topThreshold) {
                topMsg = messages[i];
                break;
            }
        }

        if (topMsg) {
            // 그 메시지가 뷰포트의 하단(overlap 제외)에 오도록 스크롤 위치 계산
            // 목표: topMsg.bottom이 화면 하단 - overlap 위치에 오게 함
            // Scroller.scrollTop = topMsg.offsetTop - (Scroller.clientHeight - overlap)
            const targetTop = topMsg.offsetTop - (scroller.clientHeight - overlap);
            return Math.max(0, targetTop);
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
