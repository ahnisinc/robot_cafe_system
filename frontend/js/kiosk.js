async function orderCoffee(
    recipeId
) {

    try {

        const response =
            await fetch(
                "/api/orders",
                {
                    method:
                        "POST",

                    headers: {
                        "Content-Type":
                            "application/json"
                    },

                    body:
                        JSON.stringify({
                            recipe_id:
                                recipeId
                        })
                }
            );


        const data =
            await response.json();


        if (!response.ok) {

            showMessage(
                data.error
                || "주문 실패"
            );

            return;
        }


        showOrder(data);


    } catch (error) {

        console.error(
            error
        );

        showMessage(
            "서버 연결 오류"
        );
    }
}


function showOrder(data) {

    myOrderId = data.order_id;

    document.getElementById("order-id").textContent = data.order_id;
    document.getElementById("order-name").textContent = data.recipe_name;
    document.getElementById("order-status").textContent =
        data.queue_position > 0
            ? "대기 " + data.queue_position + "번째"
            : "제조 중";
}


const VOICE_SECONDS = 5;


function setVoiceText(text) {

    document.getElementById("voice-text").textContent = text;
}


function recordAudio(stream, ms) {

    return new Promise(function(resolve) {

        const recorder = new MediaRecorder(stream);
        const chunks = [];

        recorder.ondataavailable = function(event) { chunks.push(event.data); };
        recorder.onstop = function() {
            resolve(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }));
        };

        recorder.start();
        setTimeout(function() { recorder.stop(); }, ms);
    });
}


async function voiceOrder() {

    const button = document.getElementById("btn-voice");
    button.disabled = true;

    try {

        let stream;

        try {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (error) {
            setVoiceText("마이크를 쓸 수 없습니다 (http://localhost:5000 에서 열었는지 확인)");
            return;
        }

        setVoiceText("듣는 중… (" + VOICE_SECONDS + "초)");
        const audio = await recordAudio(stream, VOICE_SECONDS * 1000);
        stream.getTracks().forEach(function(track) { track.stop(); });

        setVoiceText("인식 중…");
        const form = new FormData();
        form.append("audio", audio, "voice.webm");

        const response = await fetch("/api/voice-order", { method: "POST", body: form });
        const data = await response.json();

        if (!response.ok) {
            setVoiceText(data.error || "음성 주문 실패");
            return;
        }

        setVoiceText("인식: " + data.text);
        showOrder(data);

    } catch (error) {

        console.error(error);
        setVoiceText("서버 연결 오류");

    } finally {

        button.disabled = false;
    }
}


document.getElementById("btn-voice").addEventListener("click", voiceOrder);


async function sendControl(
    command
) {

    if (!command) {
        return;
    }

    try {

        const response =
            await fetch(
                "/api/control/" + command,
                { method: "POST" }
            );

        const data =
            await response.json();

        if (!response.ok) {
            showMessage(data.error || "제어 명령 실패");
            return;
        }

        if (!data.success) {
            showMessage(data.message || "제어 명령 거절");
        }

    } catch (error) {

        console.error(
            error
        );

        showMessage(
            "서버 연결 오류"
        );
    }
}


function showMessage(
    text
) {

    document
        .getElementById(
            "process-message"
        )
        .textContent =
        text;
}


for (const id of ["btn-pause", "btn-force", "btn-start"]) {

    document
        .getElementById(id)
        .addEventListener(
            "click",
            function() {
                sendControl(this.dataset.command);
            }
        );
}
