// ==========================================
// CAMPUSCONNECT CONTENT SCRIPT
// MED GARANTERT SENTRERT LOGO
// ==========================================

(function() {
    'use strict';
    
    // Sjekk om widget allerede er lagt til
    if (document.getElementById('campusconnect-widget')) {
        console.log('🦉 CampusConnect widget allerede lastet');
        return;
    }
    
    // Hent logo URL fra extension
    const logoURL = chrome.runtime.getURL('icons/owl-logo.png');
    console.log('🦉 Logo URL:', logoURL);
    
    // ==========================================
    // OPPRETT FLOATING CHAT BUTTON
    // ==========================================
    const chatButton = document.createElement('div');
    chatButton.id = 'campusconnect-widget';
    chatButton.innerHTML = `
        <button 
            id="campusconnect-chat-btn" 
            class="cc-chat-button" 
            style="background-image: url('${logoURL}');"
            title="Åpne CampusConnect AI"
            aria-label="Åpne CampusConnect AI chat"
        ></button>
    `;
    
    // ==========================================
    // OPPRETT CHAT WINDOW
    // ==========================================
    const chatWindow = document.createElement('div');
    chatWindow.id = 'campusconnect-chat-window';
    chatWindow.className = 'cc-chat-window hidden';
    chatWindow.innerHTML = `
        <div class="cc-chat-header">
            <div class="cc-header-content">
                <h3>CampusConnect AI</h3>
                <p>AI for smartere studier ved INN</p>
            </div>
            <button id="cc-close-btn" class="cc-close-btn" title="Lukk" aria-label="Lukk chat">×</button>
        </div>
        <div class="cc-chat-body" id="cc-chat-body">
            <div class="cc-welcome-message">
                <div class="cc-welcome-icon">🦉</div>
                <h4>Hei! Jeg er din CampusConnect-assistent</h4>
                <p>Spør meg om:</p>
                <ul>
                    <li>💻 PC-krav for AI-studiet</li>
                    <li>🆔 Hvordan få studentkort</li>
                    <li>🎓 Studieinfo og opptak</li>
                    <li>📚 Campusliv ved INN</li>
                </ul>
            </div>
        </div>
        <div class="cc-chat-footer">
            <textarea 
                id="cc-user-input" 
                class="cc-input-field" 
                placeholder="Skriv spørsmålet ditt her..."
                rows="2"
                aria-label="Skriv spørsmål"
            ></textarea>
            <button id="cc-send-btn" class="cc-send-button" aria-label="Send melding">
                <span>Send</span>
                <span class="cc-send-icon">📤</span>
            </button>
        </div>
        <div id="cc-status" class="cc-status hidden" role="status" aria-live="polite">
            <div class="cc-spinner"></div>
            <span>Tenker...</span>
        </div>
    `;
    
    // Legg til i DOM
    document.body.appendChild(chatButton);
    document.body.appendChild(chatWindow);
    
    // ==========================================
    // EVENT LISTENERS
    // ==========================================
    const btn = document.getElementById('campusconnect-chat-btn');
    const closeBtn = document.getElementById('cc-close-btn');
    const sendBtn = document.getElementById('cc-send-btn');
    const input = document.getElementById('cc-user-input');
    const chatBody = document.getElementById('cc-chat-body');
    const status = document.getElementById('cc-status');
    
    // Toggle chat window
    btn.addEventListener('click', () => {
        chatWindow.classList.toggle('hidden');
        if (!chatWindow.classList.contains('hidden')) {
            input.focus();
            console.log('🦉 Chat åpnet');
        } else {
            console.log('🦉 Chat lukket');
        }
    });
    
    // Lukk chat
    closeBtn.addEventListener('click', () => {
        chatWindow.classList.add('hidden');
        console.log('🦉 Chat lukket via X');
    });
    
    // Send melding ved klikk
    sendBtn.addEventListener('click', sendMessage);
    
    // Send melding ved Enter (uten Shift)
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
    
    // ==========================================
    // SEND MESSAGE FUNKSJON
    // ==========================================
    async function sendMessage() {
        const message = input.value.trim();
        
        if (!message) {
            console.log('🦉 Tom melding, ignorerer');
            return;
        }
        
        console.log('🦉 Sender melding:', message);
        
        // Fjern welcome message hvis den eksisterer
        const welcomeMsg = chatBody.querySelector('.cc-welcome-message');
        if (welcomeMsg) {
            welcomeMsg.remove();
        }
        
        // Vis brukermelding
        addMessage(message, 'user');
        input.value = '';
        
        // Vis loading status
        status.classList.remove('hidden');
        sendBtn.disabled = true;
        input.disabled = true;
        
        try {
            // Send til background script (som kaller Groq API)
            const response = await new Promise((resolve, reject) => {
                chrome.runtime.sendMessage(
                    { action: 'sendToAI', message: message },
                    (response) => {
                        if (chrome.runtime.lastError) {
                            reject(new Error(chrome.runtime.lastError.message));
                        } else if (response && response.success) {
                            resolve(response.response);
                        } else {
                            reject(new Error(response?.error || 'Ukjent feil'));
                        }
                    }
                );
            });
            
            console.log('🦉 Mottok svar fra AI');
            addMessage(response, 'ai');
            
        } catch (error) {
            console.error('🦉 Feil:', error);
            addMessage('❌ Beklager, noe gikk galt. Prøv igjen senere.', 'ai');
        } finally {
            // Skjul loading og aktiver inputs
            status.classList.add('hidden');
            sendBtn.disabled = false;
            input.disabled = false;
            input.focus();
        }
    }
    
    // ==========================================
    // ADD MESSAGE TIL CHAT
    // ==========================================
    function addMessage(text, sender) {
        const messageDiv = document.createElement('div');
        messageDiv.className = `cc-message cc-message-${sender}`;
        
        const bubble = document.createElement('div');
        bubble.className = 'cc-message-bubble';
        bubble.textContent = text;
        
        messageDiv.appendChild(bubble);
        chatBody.appendChild(messageDiv);
        
        // Scroll til bunnen
        chatBody.scrollTop = chatBody.scrollHeight;
        
        console.log(`🦉 Melding lagt til (${sender}):`, text.substring(0, 50) + '...');
    }
    
    console.log('🦉 CampusConnect Content Script loaded successfully!');
    console.log('🦉 Logo path:', logoURL);
})();
