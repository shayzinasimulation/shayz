// ========================================
// SHAYZ.WORLD - Experience Engine
// ========================================

const enterScreen = document.getElementById('enter-screen');
const wakeTrigger = document.getElementById('wake-trigger');
const bootLog = document.getElementById('boot-log');
const jumpscare = document.getElementById('jumpscare');
const revealScreen = document.getElementById('reveal-screen');
const mainHub = document.getElementById('main-hub');
const canvas = document.getElementById('scare-canvas');
const ctx = canvas.getContext('2d');
const cursor = document.getElementById('custom-cursor');
const moreTrigger = document.getElementById('more-trigger');
const hubDropdown = document.getElementById('hub-dropdown');
const progressStatus = document.querySelector('.progress-status');

let audioCtx = null;
let scareInterval;
let streamTimer;
let progressTimer;
const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// 1. Initialize
function init() {
    const width = window.innerWidth;
    const pixelScale = width <= 480 ? 0.55 : width <= 768 ? 0.65 : 0.6;
    canvas.width = Math.floor(window.innerWidth * pixelScale);
    canvas.height = Math.floor(window.innerHeight * pixelScale);
    ctx.imageSmoothingEnabled = false;
}
window.addEventListener('resize', init);
init();

// 2. Data Stream Logic (Starting Page Fuss)
function startDataStream() {
    if (prefersReducedMotion) {
        progressStatus.textContent = 'HARVESTING_DATA: 100%';
        return;
    }

    const isSmallScreen = window.matchMedia('(max-width: 768px)').matches;
    const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()_+-=[]{}|;:,.<>?/░▒▓█";
    const streamInterval = isSmallScreen ? 120 : 50;
    const progressInterval = isSmallScreen ? 220 : 150;
    const maxLines = isSmallScreen ? 25 : 50;
    const lineLength = isSmallScreen ? 14 : 20;

    clearInterval(streamTimer);
    clearInterval(progressTimer);

    streamTimer = setInterval(() => {
        if (!enterScreen.style.display || enterScreen.style.display !== 'none') {
            const line = document.createElement('div');
            line.style.opacity = Math.random();
            let text = "";
            for (let i = 0; i < lineLength; i++) text += chars[Math.floor(Math.random() * chars.length)];
            line.textContent = text;
            bootLog.appendChild(line);
            if (bootLog.childNodes.length > maxLines) bootLog.removeChild(bootLog.firstChild);
        }
    }, streamInterval);

    let progress = 0;
    progressTimer = setInterval(() => {
        progress += Math.floor(Math.random() * 2);
        if (progress > 100) {
            progress = 100;
            clearInterval(progressTimer);
        }
        progressStatus.textContent = `HARVESTING_DATA: ${progress}%`;
    }, progressInterval);
}

// 3. Audio Engine
function playTerrorSound() {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const duration = 1.0;
    const masterGain = audioCtx.createGain();
    masterGain.gain.setValueAtTime(1.8, audioCtx.currentTime);
    masterGain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + duration);
    masterGain.connect(audioCtx.destination);

    const osc = audioCtx.createOscillator();
    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(60, audioCtx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(10, audioCtx.currentTime + duration);
    osc.connect(masterGain);
    osc.start();
    osc.stop(audioCtx.currentTime + duration);

    const screech = audioCtx.createOscillator();
    screech.type = 'square';
    screech.frequency.setValueAtTime(1000, audioCtx.currentTime);
    screech.frequency.exponentialRampToValueAtTime(200, audioCtx.currentTime + 0.5);
    screech.connect(masterGain);
    screech.start();
    screech.stop(audioCtx.currentTime + 0.5);
}

// 4. Jumpscare Visuals
function drawScare() {
    if (!jumpscare.classList.contains('active')) return;
    ctx.fillStyle = Math.random() > 0.85 ? '#fff' : '#000';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    const cx = canvas.width / 2;
    const cy = canvas.height / 2;

    ctx.strokeStyle = '#fff';
    ctx.lineWidth = Math.random() * 40;
    
    ctx.beginPath();
    ctx.arc(cx + (Math.random()-0.5)*100, cy + (Math.random()-0.5)*100, 200 + Math.random()*100, 0, Math.PI*2);
    ctx.stroke();

    // Red eyes
    ctx.fillStyle = '#f00';
    ctx.beginPath();
    ctx.arc(cx - 100 + (Math.random()-0.5)*40, cy - 50, 20 + Math.random()*30, 0, Math.PI*2);
    ctx.arc(cx + 100 + (Math.random()-0.5)*40, cy - 50, 20 + Math.random()*30, 0, Math.PI*2);
    ctx.fill();

    scareInterval = requestAnimationFrame(drawScare);
}

// 5. State Transitions
function triggerScare() {
    enterScreen.style.display = 'none';
    clearInterval(streamTimer);
    clearInterval(progressTimer);
    jumpscare.classList.add('active');
    jumpscare.style.display = 'flex';
    
    playTerrorSound();
    drawScare();
    if (navigator.vibrate) navigator.vibrate([200, 100, 200]);

    setTimeout(() => {
        jumpscare.classList.remove('active');
        jumpscare.style.display = 'none';
        cancelAnimationFrame(scareInterval);
        
        revealScreen.style.display = 'flex';
        setTimeout(() => revealScreen.classList.add('reveal-active'), 100);

        setTimeout(() => {
            revealScreen.style.opacity = '0';
            setTimeout(() => {
                revealScreen.style.display = 'none';
                mainHub.style.display = 'flex';
                document.body.style.overflowY = 'auto';
            }, 1000);
        }, 3500);
    }, 850);
}

wakeTrigger.addEventListener('click', triggerScare);
wakeTrigger.addEventListener('touchstart', triggerScare, { passive: true });

// 6. Hub Dynamics (Desktop only)
if (window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
    document.addEventListener('mousemove', (e) => {
        if (cursor) {
            cursor.style.left = e.clientX + 'px';
            cursor.style.top = e.clientY + 'px';
        }
        
        if (mainHub.style.display === 'flex') {
            const x = (e.clientX / window.innerWidth - 0.5) * 15;
            const y = (e.clientY / window.innerHeight - 0.5) * 15;
            const linksContainer = document.querySelector('.links-container');
            if (linksContainer) {
                linksContainer.style.transform = `translate(${x}px, ${y}px)`;
            }
        }
    });
}

// Magnetic links (Desktop only)
if (window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
    const magnets = document.querySelectorAll('.magnetic');
    magnets.forEach(m => {
        m.addEventListener('mousemove', (e) => {
            const rect = m.getBoundingClientRect();
            const x = e.clientX - rect.left - rect.width / 2;
            const y = e.clientY - rect.top - rect.height / 2;
            m.style.transform = `translate(${x * 0.2}px, ${y * 0.2}px) scale(1.02)`;
            document.body.classList.add('cursor-hover');
        });
        m.addEventListener('mouseleave', () => {
            m.style.transform = '';
            document.body.classList.remove('cursor-hover');
        });
    });
}

moreTrigger.addEventListener('click', () => {
    hubDropdown.classList.toggle('show');
    moreTrigger.querySelector('.link-sub').textContent = 
        hubDropdown.classList.contains('show') ? 'COLLAPSE NETWORK' : 'PROJECTS & SOURCE';
});

// Start the starting page fuss
window.onload = () => {
    startDataStream();
};
