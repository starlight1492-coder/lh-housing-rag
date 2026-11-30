(() => {
  "use strict";

  const isMock = document.body.dataset.chatMode !== "api";
  const chatMain = document.querySelector("#chat-main");
  const chatScroll = document.querySelector("#chat-scroll");
  const chatLog = document.querySelector("#chat-log");
  const welcome = document.querySelector("#welcome");
  const chatStatus = document.querySelector("#chat-status");
  const chatForm = document.querySelector("#chat-form");
  const questionInput = document.querySelector("#question");
  const sendButton = document.querySelector("#send-message");
  const guideToggle = document.querySelector("#guide-toggle");
  const guidePanel = document.querySelector("#guide-panel");
  const guideClose = document.querySelector("#guide-close");
  const guideOverlay = document.querySelector("#guide-overlay");
  const mobileGuide = window.matchMedia("(max-width: 820px)");

  const routeLabels = {
    SQL: "MariaDB 검색",
    ES: "Elasticsearch 검색",
    BOTH: "MariaDB와 Elasticsearch 검색",
    OUT_OF_SCOPE: "서비스 범위 외 질문",
    CLARIFY: "추가 정보 필요"
  };

  const mockHousingNotice = {
    type: "SQL",
    title: "경기 지역 행복주택 입주자 모집공고 (예시)",
    url: "https://example.com/",
  };
  const mockRentalNotice = {
    type: "SQL",
    title: "국민임대주택 입주자 모집공고 (예시)",
  };
  const mockFaq = {
    type: "ES",
    title: "주택청약 FAQ (예시 인용)",
    file_name: "2024 주택청약 FAQ.pdf",
    page_label: "12",
    reference_date: "2024년",
  };
  const mockSupplyPlan = {
    type: "ES",
    title: "완주삼봉 공급계획 (예시 인용)",
    file_name: "2026년LH연간주택토지공급계획안내.pdf",
    page_label: "18",
    reference_date: "2026년 3월",
  };
  const mockExamples = [
    {
      match: /행복주택.*(?:조건|자격)|(?:조건|자격).*행복주택/,
      answer: "경기 지역 행복주택 공고 예시를 찾았어요. 먼저 공고의 모집 단지와 접수 일정을 확인해 보세요.\n\n신청 조건은 청년·신혼부부 등 공급 대상별로 구분됩니다. 소득, 자산, 무주택 기준과 증빙 서류는 해당 공고의 신청 자격 항목을 확인해 주세요.",
      route: "BOTH",
      sources: [mockHousingNotice, mockFaq],
    },
    {
      match: /행복주택/,
      answer: "아래는 경기도 행복주택 모집공고의 표시 예시예요. 지원할 공고를 고를 때는 모집 단지, 신청 기간, 공급 대상 순으로 확인해 보세요.\n\n관심 있는 시·군이나 단지명이 있으면 질문에 함께 넣어 보세요.",
      route: "SQL",
      sources: [mockHousingNotice],
    },
    {
      match: /국민임대/,
      answer: "국민임대주택의 접수 여부는 각 공고의 신청 시작일과 마감일을 기준으로 확인할 수 있어요.\n\n아래 공고는 화면 확인용 예시입니다. 실제 접수 상태와 마감 시간은 해당 모집공고에서 확인해 주세요.",
      route: "SQL",
      sources: [mockRentalNotice],
    },
    {
      match: /특별공급|일반공급/,
      answer: "특별공급은 공고에서 정한 유형별 신청 자격을 확인해야 해요. 일반공급은 해당 공고의 일반공급 자격과 선정 기준을 적용해요.\n\n특별공급 유형과 세부 기준은 주택 유형과 공고에 따라 달라질 수 있어요.",
      route: "ES",
      sources: [mockFaq],
    },
    {
      match: /완주삼봉/,
      answer: "완주삼봉의 전용면적별 공급호수를 가상 수치로 표시했어요.\n\n29㎡ 10호\n36㎡ 20호\n46㎡ 15호\n\n공급계획은 변경될 수 있으므로 실제 공급호수는 최신 모집공고에서 확인해 주세요.",
      route: "ES",
      sources: [mockSupplyPlan],
    },
  ];
  const defaultMockAnswer = {
    answer: "모집공고와 청약 FAQ 출처를 함께 표시하는 예시 답변이에요. 추천 질문을 선택하면 모집공고, 공급계획, FAQ가 각각 어떻게 표시되는지 살펴볼 수 있어요.",
    route: "BOTH",
    sources: [mockHousingNotice, mockFaq],
  };

  let activeRequest = null;
  let isComposing = false;

  function requestMock(question, signal) {
    const keywords = question.replace(/\s/g, "");
    const example = mockExamples.find(({ match }) => match.test(keywords));
    return new Promise((resolve, reject) => {
      const timer = window.setTimeout(() => {
        signal.removeEventListener("abort", onAbort);
        if (question === "/mock-error") {
          reject(new Error("Mock 오류 예시입니다. 요청 실패와 다시 시도 동작을 확인할 수 있어요."));
          return;
        }
        resolve(example ?? defaultMockAnswer);
      }, 650);

      function onAbort() {
        window.clearTimeout(timer);
        reject(signal.reason);
      }

      signal.addEventListener("abort", onAbort, { once: true });
    });
  }

  async function requestApi(question, signal) {
    let response;
    try {
      response = await fetch("/rag", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ question }),
        signal,
      });
    } catch {
      throw new Error("서버에 연결할 수 없어요. 연결 상태를 확인한 뒤 다시 시도해 주세요.");
    }

    if (!response.ok) {
      throw new Error(`서버에서 응답을 받지 못했어요 (HTTP ${response.status}). 잠시 후 다시 시도해 주세요.`);
    }

    try {
      return await response.json();
    } catch {
      throw new Error("서버 응답을 읽을 수 없어요. 잠시 후 다시 시도해 주세요.");
    }
  }

  function optionalText(value) {
    return typeof value === "string" ? value.trim() : "";
  }

  function optionalLabel(value) {
    return Number.isFinite(value) ? String(value) : optionalText(value);
  }

  function safeSourceUrl(value) {
    const text = optionalText(value);
    if (!/^https?:\/\//i.test(text)) return "";

    try {
      const url = new URL(text);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return "";
      return url.href;
    } catch {
      return "";
    }
  }

  function normalizeSource(rawSource) {
    const { type, title, file_name, page_label, url, reference_date } = rawSource ?? {};
    return {
      type: type === "SQL" || type === "ES" ? type : "",
      title: optionalText(title),
      fileName: optionalText(file_name),
      pageLabel: optionalLabel(page_label),
      url: safeSourceUrl(url),
      referenceDate: optionalLabel(reference_date),
    };
  }

  function normalizeResponse(payload) {
    const { answer, route, sources } = payload ?? {};
    if (!optionalText(answer) || typeof route !== "string" || !Object.hasOwn(routeLabels, route)) {
      throw new Error("서버 응답 형식이 올바르지 않아요. 잠시 후 다시 시도해 주세요.");
    }

    const sourceItems = Array.isArray(sources) ? sources.map(normalizeSource) : [];
    return {
      answer: answer.trim(),
      route,
      sources: sourceItems.filter((source) => (
        source.title || source.fileName || source.pageLabel || source.url || source.referenceDate
      )),
    };
  }

  function createElement(tag, className, text) {
    const element = document.createElement(tag);
    element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function icon(name) {
    const svgNamespace = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNamespace, "svg");
    const use = document.createElementNS(svgNamespace, "use");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", `#icon-${name}`);
    svg.append(use);
    return svg;
  }

  function createMessage(role, avatarName) {
    const message = createElement("article", `message message--${role}`);
    const avatar = createElement("span", "message-avatar");
    const content = createElement("div", "message-content");
    const heading = createElement("div", "message-heading");
    const author = role === "user" ? "나" : "청약 AI 도우미";
    const bubble = createElement("div", "message-bubble");

    avatar.append(icon(avatarName));
    heading.append(createElement("span", "message-author", author));
    content.append(heading, bubble);
    message.append(avatar, content);
    return { message, content, heading, bubble };
  }

  function renderQuestion(question) {
    const { message, bubble } = createMessage("user", "user");
    bubble.append(createElement("p", "message-text", question));
    return message;
  }

  function renderPending() {
    const { message, bubble } = createMessage("assistant", "sparkle");
    const indicator = createElement("span", "loading-indicator");
    indicator.setAttribute("aria-hidden", "true");
    indicator.append(document.createElement("span"), document.createElement("span"), document.createElement("span"));
    message.classList.add("is-pending");
    bubble.classList.add("loading-bubble");
    bubble.append(indicator, createElement("p", "message-text", "답변을 준비하고 있어요."));
    return message;
  }

  function renderSources(sources) {
    const section = createElement("section", "message-sources");
    const list = createElement("ul", "source-list");
    section.append(createElement("h3", "sources-heading", "참고 출처"), list);

    for (const source of sources) {
      const item = createElement("li", "source-item");
      const sourceIcon = createElement("span", "source-icon");
      const content = createElement("div", "source-content");
      const metadata = createElement("div", "source-meta");

      sourceIcon.append(icon("file"));
      const title = source.title || source.fileName;
      if (title) content.append(createElement("p", "source-title", title));

      if (source.type) metadata.append(createElement("span", "source-type", source.type));
      if (source.title && source.fileName) metadata.append(createElement("span", "source-file", source.fileName));
      if (source.pageLabel) metadata.append(createElement("span", "source-page", `PDF 페이지 ${source.pageLabel}`));
      if (source.referenceDate) metadata.append(createElement("span", "source-date", `기준 ${source.referenceDate}`));
      if (metadata.childElementCount) content.append(metadata);

      if (source.url) {
        const label = isMock ? "예시 상세 링크" : "상세공고 보기";
        const link = createElement("a", "source-link", label);
        link.href = source.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.append(icon("external"), createElement("span", "sr-only", " (새 탭에서 열림)"));
        content.append(link);
      }

      item.append(sourceIcon, content);
      list.append(item);
    }

    if (sources.some((source) => source.type === "ES")) {
      const notice = createElement("p", "source-note");
      notice.append(
        icon("info"),
        createElement("span", "source-note-text", "2024년 FAQ와 2026년 3월 공급계획은 최신 정보와 다를 수 있습니다."),
      );
      section.append(notice);
    }
    return section;
  }

  async function writeClipboard(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch {
      // Try the fallback when clipboard permission is denied in a preview.
    }

    const previousFocus = document.activeElement;
    const clipboardInput = document.createElement("textarea");
    clipboardInput.value = text;
    clipboardInput.readOnly = true;
    clipboardInput.tabIndex = -1;
    clipboardInput.style.position = "fixed";
    clipboardInput.style.opacity = "0";
    document.body.append(clipboardInput);
    clipboardInput.focus({ preventScroll: true });
    clipboardInput.select();
    try {
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      clipboardInput.remove();
      previousFocus?.focus({ preventScroll: true });
    }
  }

  function copyAction(answer) {
    const actions = createElement("div", "message-actions");
    const button = createElement("button", "copy-button");
    button.type = "button";
    let resetTimer;

    function update(label, iconName) {
      button.replaceChildren(icon(iconName), createElement("span", "action-label", label));
    }

    update("답변 복사", "copy");
    button.addEventListener("click", async () => {
      const copied = await writeClipboard(answer);
      if (!button.isConnected) return;

      update(copied ? "복사됨" : "복사 실패", copied ? "check" : "copy");
      chatStatus.textContent = copied ? "답변을 복사했어요." : "답변을 복사하지 못했어요. 답변을 직접 선택해 복사할 수 있어요.";
      window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(() => {
        if (button.isConnected) update("답변 복사", "copy");
      }, 2200);
    });

    actions.append(button);
    return actions;
  }

  function renderAnswer({ answer, route, sources }) {
    const { message, content, heading, bubble } = createMessage("assistant", "sparkle");
    const badge = createElement("span", "route-badge", route);
    badge.dataset.route = route;
    badge.title = routeLabels[route];
    badge.prepend(createElement("span", "sr-only", "검색 대상 "));
    heading.append(badge);
    if (isMock) heading.append(createElement("span", "mock-badge", "Mock 응답"));
    bubble.append(createElement("p", "message-text", answer), copyAction(answer));
    if (sources.length) content.append(renderSources(sources));
    return message;
  }

  function renderError(question, explanation) {
    const { message, bubble } = createMessage("assistant", "alert");
    const content = createElement("div", "error-content");
    const retry = createElement("button", "retry-button");
    retry.type = "button";
    retry.append(icon("retry"), createElement("span", "action-label", "다시 시도"));
    retry.addEventListener("click", () => {
      sendQuestion(question, message === chatLog.lastElementChild ? message : null);
    });
    content.append(createElement("p", "message-text", explanation), retry);
    message.classList.add("is-error");
    bubble.classList.add("error-bubble");
    bubble.append(content);
    return message;
  }

  function scrollToLatest() {
    window.requestAnimationFrame(() => {
      if (welcome.hidden) chatScroll.scrollTop = chatScroll.scrollHeight;
    });
  }

  function updateComposer() {
    questionInput.style.height = "auto";
    questionInput.style.height = `${Math.min(questionInput.scrollHeight, 120)}px`;
    sendButton.disabled = Boolean(activeRequest) || isComposing || !questionInput.value.trim();
  }

  function updatePendingControls() {
    for (const retry of chatLog.querySelectorAll(".retry-button")) {
      retry.disabled = Boolean(activeRequest);
    }
    updateComposer();
  }

  async function sendQuestion(question, previousError = null) {
    if (!question || activeRequest) return;

    const request = new AbortController();
    activeRequest = request;
    welcome.hidden = true;
    const pending = renderPending();
    if (previousError) {
      previousError.replaceWith(pending);
    } else {
      chatLog.append(renderQuestion(question), pending);
    }
    updatePendingControls();
    scrollToLatest();

    try {
      const requestAnswer = isMock ? requestMock : requestApi;
      const payload = await requestAnswer(question, request.signal);
      if (activeRequest === request) pending.replaceWith(renderAnswer(normalizeResponse(payload)));
    } catch (error) {
      if (activeRequest === request) pending.replaceWith(renderError(question, error.message));
    } finally {
      if (activeRequest === request) {
        activeRequest = null;
        updatePendingControls();
        scrollToLatest();
      }
    }
  }

  function setGuide(open, restoreFocus = false) {
    const showDrawer = mobileGuide.matches && open;
    guidePanel.classList.toggle("is-open", showDrawer);
    guidePanel.inert = mobileGuide.matches && !showDrawer;
    chatMain.inert = showDrawer;
    guideOverlay.hidden = !showDrawer;
    guideToggle.setAttribute("aria-expanded", String(!mobileGuide.matches || showDrawer));
    guideToggle.setAttribute("aria-label", showDrawer ? "이용 안내 닫기" : "이용 안내 열기");

    if (showDrawer) guideClose.focus();
    if (restoreFocus) guideToggle.focus();
  }

  guideToggle.addEventListener("click", () => {
    const open = !guidePanel.classList.contains("is-open");
    setGuide(open, !open);
  });
  guideClose.addEventListener("click", () => setGuide(false, true));
  guideOverlay.addEventListener("click", () => setGuide(false, true));
  mobileGuide.addEventListener("change", () => setGuide(false));
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && guidePanel.classList.contains("is-open")) setGuide(false, true);
  });

  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const question = questionInput.value.trim();
    if (activeRequest || isComposing || !question) return;

    questionInput.value = "";
    sendQuestion(question);
  });

  questionInput.addEventListener("input", updateComposer);
  questionInput.addEventListener("compositionstart", () => {
    isComposing = true;
    updateComposer();
  });
  questionInput.addEventListener("compositionend", () => {
    isComposing = false;
    updateComposer();
  });
  questionInput.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!event.repeat) chatForm.requestSubmit();
  });

  for (const suggestion of document.querySelectorAll(".suggestion[data-question]")) {
    suggestion.addEventListener("click", () => {
      questionInput.value = suggestion.dataset.question;
      updateComposer();
      questionInput.focus();
      questionInput.setSelectionRange(questionInput.value.length, questionInput.value.length);
    });
  }

  document.querySelector("#new-chat").addEventListener("click", () => {
    const previousRequest = activeRequest;
    activeRequest = null;
    previousRequest?.abort();
    chatLog.replaceChildren();
    chatStatus.textContent = "";
    chatScroll.scrollTop = 0;
    welcome.hidden = false;
    questionInput.value = "";
    isComposing = false;
    updateComposer();
    setGuide(false);
    questionInput.focus({ preventScroll: true });
  });

  document.querySelector("#mode-indicator").dataset.mode = isMock ? "mock" : "api";
  document.querySelector("#mode-label").textContent = isMock ? "Mock 모드" : "실제 API";
  document.querySelector("#mock-disclaimer").hidden = !isMock;
  setGuide(false);
  updateComposer();
})();
