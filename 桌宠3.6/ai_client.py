import requests
import config
import json

class AIClient:
    def __init__(self):
        self.api_key = config.AI_API_KEY
        self.api_url = config.AI_API_URL
        self.model = config.AI_MODEL
        self.enabled = config.AI_ENABLED and self.api_key != "YOUR_DEEPSEEK_API_KEY"

    def configure(self, api_key=None, api_url=None, model=None, enabled=None):
        if api_key is not None:
            self.api_key = str(api_key).strip()
        if api_url is not None:
            self.api_url = str(api_url).strip()
        if model is not None:
            self.model = str(model).strip()
        if enabled is None:
            enabled_flag = self.enabled
        else:
            enabled_flag = bool(enabled)

        if not self.api_key or self.api_key == "YOUR_DEEPSEEK_API_KEY":
            self.enabled = False
        else:
            self.enabled = enabled_flag

    def _post(self, messages, temperature=0.7):
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }
        data = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature
        }
        response = requests.post(self.api_url, headers=headers, json=data, timeout=10)
        response.raise_for_status()
        result = response.json()
        return result["choices"][0]["message"]["content"].strip()

    def _safe_json_loads(self, text):
        if text is None:
            return None
        t = str(text).strip()
        try:
            return json.loads(t)
        except Exception:
            pass

        if t.startswith("```"):
            lines = [ln for ln in t.splitlines() if not ln.strip().startswith("```")]
            t2 = "\n".join(lines).strip()
            try:
                return json.loads(t2)
            except Exception:
                pass

        start = t.find("{")
        end = t.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(t[start : end + 1])
            except Exception:
                return None
        return None

    def generate_dialogue(self, state, hunger, happiness, energy):
        if not self.enabled:
            return None
        
        prompt = f"""你是一个桌面钓鱼宠物。
当前状态摘要: {state}
饥饿度: {hunger}/100
快乐度: {happiness}/100
精力: {energy}/100

请结合“当前状态摘要”和数值，根据当前情况说一句话。语气要可爱、调皮，字数控制在20字以内。
直接输出说话内容，不要带引号或其他解释。"""

        try:
            return self._post([{"role": "user", "content": prompt}], temperature=0.7)
        except Exception as e:
            print(f"AI API Error: {e}")
            
        return None

    def generate_branch_dialogue(self, persona, state, hunger, happiness, energy, favor, history_messages):
        if not self.enabled:
            return None

        system = f"""你是一个桌面宠物。请严格遵守人设：
{persona}

你将进行一段可互动对话。每次输出必须是严格 JSON，且只输出 JSON，不要多余文字。
JSON 格式:
{{
  "say": "桌宠要说的话(<=30字)",
  "options": ["给用户的选项1(<=15字)", "给用户的选项2(<=15字)"],
  "end": false
}}
规则:
- options 可省略或输出空数组（表示让用户自定义回答）
- 如果输出 options，则必须给 2 个不同选项，且尽量“截然不同”
- 两个选项都可以是“增加各种值”的正向选项
- 当你认为该结束时，把 end 设为 true
- 你的 say 必须结合“当前状态摘要”里提到的情况（例如：钓鱼中/睡觉/隐身/固定/背包/积分等），不要忽略
"""

        context = f"""当前状态摘要: {state}
饥饿度: {int(hunger)}/100
快乐度: {int(happiness)}/100
精力: {int(energy)}/100
好感度: {int(favor)}/100
"""

        messages = [{"role": "system", "content": system}]
        messages.extend(history_messages or [])
        messages.append({"role": "user", "content": context})

        def _validate_and_build(data):
            if not isinstance(data, dict):
                return None
            say = str(data.get("say", "")).strip()
            end = bool(data.get("end", False))
            if not say:
                return None
            raw_options = data.get("options", [])
            options_out = []
            if isinstance(raw_options, list):
                cleaned = []
                for o in raw_options:
                    s = str(o).strip()
                    if s:
                        cleaned.append(s)
                if len(cleaned) >= 2:
                    o1 = cleaned[0]
                    o2 = next((x for x in cleaned[1:] if x != o1), "")
                    if o2:
                        options_out = [o1, o2]
            return {"say": say, "options": options_out, "end": end}

        last_raw = None
        for attempt in range(2):
            try:
                text = self._post(messages, temperature=0.8)
                last_raw = text
                data = self._safe_json_loads(text)
                out = _validate_and_build(data)
                if out:
                    return out
            except Exception as e:
                print(f"AI API Error: {e}")
                last_raw = None

            if attempt == 0:
                repair = f"""你上一次输出不符合要求。请只输出严格 JSON。options 可以省略或空数组；如果给 options，则必须是两个不同选项。
错误输出(供参考，不要复述): {str(last_raw)[:200]}"""
                messages.append({"role": "user", "content": repair})
        return None

    def evaluate_user_reply(self, persona, state, hunger, happiness, energy, favor, pet_say, user_reply):
        if not self.enabled:
            return None

        system = f"""你是一个桌面宠物的“数值裁判”。请严格遵守人设（用于语气参考）：
{persona}

你需要根据用户的自定义回复，判断它会影响哪些数值，并给出增减幅度。
每次输出必须是严格 JSON，且只输出 JSON，不要多余文字。
JSON 格式:
{{
  "pet_reply": "桌宠的回复(<=30字)",
  "effects": {{
    "favor": 0,
    "hunger": 0,
    "happiness": 0,
    "energy": 0
  }}
}}
规则:
- effects 中的数值是整数，可正可负，范围 -15 到 15
- favor 为好感度：友好/关心/夸奖/道歉通常增加；冷淡/攻击/命令式通常减少
- hunger 数值越高越饿：用户承诺喂食/请它吃东西可让 hunger 下降；让它加班/熬夜可让 hunger 上升
- happiness 越高越开心：夸奖/陪伴通常增加；嫌弃/忽视通常减少
- energy 越高越有精力：让它休息/睡觉通常增加；让它忙碌/熬夜通常减少
- 只调整你认为相关的项，不相关就填 0
- pet_reply 要结合“当前状态摘要”与用户回复来写，不要写成通用回复
"""

        context = f"""当前状态摘要: {state}
饥饿度: {int(hunger)}/100
快乐度: {int(happiness)}/100
精力: {int(energy)}/100
好感度: {int(favor)}/100

桌宠刚才说: {str(pet_say)[:60]}
用户自定义回复: {str(user_reply)[:120]}
"""

        def _validate_and_build(data):
            if not isinstance(data, dict):
                return None
            pet_reply = str(data.get("pet_reply", "")).strip()
            effects = data.get("effects", {})
            if not pet_reply or not isinstance(effects, dict):
                return None

            out = {"pet_reply": pet_reply, "effects": {}}
            for k in ("favor", "hunger", "happiness", "energy"):
                try:
                    v = int(effects.get(k, 0))
                except Exception:
                    v = 0
                v = max(-15, min(15, v))
                out["effects"][k] = v
            return out

        messages = [{"role": "system", "content": system}, {"role": "user", "content": context}]
        last_raw = None
        for attempt in range(2):
            try:
                text = self._post(messages, temperature=0.3)
                last_raw = text
                data = self._safe_json_loads(text)
                out = _validate_and_build(data)
                if out:
                    return out
            except Exception as e:
                print(f"AI API Error: {e}")
                last_raw = None

            if attempt == 0:
                repair = f"""你上一次输出不符合要求。请只输出严格 JSON，且必须包含 pet_reply 与 effects 四项。
错误输出(供参考，不要复述): {str(last_raw)[:200]}"""
                messages.append({"role": "user", "content": repair})
        return None
