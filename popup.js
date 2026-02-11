// ==========================================
// POPUP SCRIPT - FORENKLET VERSJON
// API-kall håndteres av background.js
// ==========================================

let elements = {};

document.addEventListener('DOMContentLoaded', () => {
    initializeElements();
    attachEventListeners();
});

function initializeElements() {
    elements = {
        chatContainer: document.getElementById('chatContainer'),
        userInput: document.getElementById('userInput'),
        sendButton: document.getElementById('sendButton'),
        statusIndicator: document.getElementById('statusIndicator')
    };
}

// ==========================================
// EVENT LISTENERS
// ==========================================

function attachEventListeners() {
    // Send message
    elements.sendButton.addEventListener('click', handleSendMessage);
    
    // Enter key to send
    elements.userInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleSendMessage();
        }
    });
}

// ==========================================
// MESSAGE HANDLING
// ==========================================

async function handleSendMessage() {
    const message = elements.userInput.value.trim();
    
    if (!message) return;
    
    // Clear input and show user message
    elements.userInput.value = '';
    addMessage(message, 'user');
    
    // Show loading state
    setLoadingState(true);
    
    try {
        // Send to background script (handles CORS)
        const response = await sendMessageToBackground(message);
        addMessage(response, 'ai');
    } catch (error) {
        console.error('Error:', error);
        addMessage('❌ Beklager, noe gikk galt. Sjekk API-nøkkelen i background.js eller prøv igjen senere.', 'ai');
    } finally {
        setLoadingState(false);
    }
}

function sendMessageToBackground(message) {
    return new Promise((resolve, reject) => {
        chrome.runtime.sendMessage(
            { action: 'sendToAI', message: message },
            (response) => {
                if (chrome.runtime.lastError) {
                    reject(new Error(chrome.runtime.lastError.message));
                } else if (response.success) {
                    resolve(response.response);
                } else {
                    reject(new Error(response.error));
                }
            }
        );
    });
}

function addMessage(text, sender) {
    // Remove welcome message if exists
    const welcomeMessage = elements.chatContainer.querySelector('.welcome-message');
    if (welcomeMessage) {
        welcomeMessage.remove();
    }
    
    const messageDiv = document.createElement('div');
    messageDiv.className = `message message-${sender}`;
    
    const bubbleDiv = document.createElement('div');
    bubbleDiv.className = 'message-bubble';
    bubbleDiv.textContent = text;
    
    messageDiv.appendChild(bubbleDiv);
    elements.chatContainer.appendChild(messageDiv);
    
    // Scroll to bottom
    elements.chatContainer.scrollTop = elements.chatContainer.scrollHeight;
}

// ==========================================
// UTILITY FUNCTIONS
// ==========================================

function setLoadingState(isLoading) {
    elements.sendButton.disabled = isLoading;
    elements.userInput.disabled = isLoading;
    
    if (isLoading) {
        elements.statusIndicator.classList.remove('hidden');
    } else {
        elements.statusIndicator.classList.add('hidden');
    }
}
