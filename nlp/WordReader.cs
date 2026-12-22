using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

namespace AIBox
{
    /// <summary>
    /// Guesses what a short chat message is about. No dependencies, no network. Works in Unity and in any C# project.
    /// The model looks at words, pairs of words and pieces of words. Same rules and same answers as word_reader.py.
    /// </summary>
    public sealed class WordReader
    {
        const int Buckets = 65536;
        const string Allowed = "abcdefghijklmnopqrstuvwxyz0123456789áàâãéêíóôõúüç.,!?;:'\"()-/+*=%&#@_$";
        static readonly Regex Word = new Regex("[a-z0-9áàâãéêíóôõúüç]+", RegexOptions.CultureInvariant);
        static readonly Regex Piece = new Regex("[a-z0-9]+|[?!]", RegexOptions.CultureInvariant);
        static readonly Regex Stretched = new Regex(@"([^\W\d_])\1{2,}", RegexOptions.CultureInvariant);
        static readonly Regex Laugh = new Regex("^(?:(j?(?=[kas]*k[kas]*k)[kas]{4,}|j?k{2,}|(rs){2,}|rs|a?(ha){2,}h?|(he){2,}|lo+l|(lol)+|lma+o+|rofl))$", RegexOptions.CultureInvariant);

        /// <summary>Chat shorthand, English and Portuguese, written out before the message is read.</summary>
        static readonly Dictionary<string, string> Shorthand = (
            "vc=você|vcs=vocês|q=que|oq=o que|pq=por que|n=não|ñ=não|hj=hoje|blz=beleza|" +
            "vlw=valeu|vlww=valeu|obg=obrigado|obgd=obrigado|brigado=obrigado|brigadao=obrigado|brigadão=obrigado|tmj=valeu|cmg=comigo|" +
            "ctg=contigo|ngm=ninguém|msm=mesmo|vdd=verdade|dms=demais|mt=muito|mto=muito|tb=também|tbm=também|" +
            "qm=quem|qnd=quando|qro=quero|aq=aqui|vo=vou|iae=e aí|eae=e aí|iai=e aí|eai=e aí|" +
            "cê=você|fds=fim de semana|pfv=por favor|pf=por favor|sdds=saudades|vsf=vai se foder|x1=jogar uma partida|u=you|r=are|" +
            "ur=you're|youre=you're|im=i'm|dont=don't|cant=can't|whats=what's|thats=that's|idk=i don't know|rn=right now|" +
            "pls=please|plz=please|ty=thank you|thx=thank you|tysm=thank you so much|tyvm=thank you very much|sup=what's up|wassup=what's up|wtf=what the fuck|" +
            "gimme=give me|1v1=play a match|gg=good game|brb=be right back|" +
            "nn=não|agr=agora|fzr=fazer|dps=depois|dnv=de novo|gnt=gente|tlgd=tá ligado|tlg=tá ligado|pprt=de verdade|vms=vamos|vamo=vamos|sla=sei lá|" +
            "hrs=horas|ent=então|tmb=também|gst=gosto|mds=meu deus|pqp=puta que pariu|krl=caralho|slk=cê é louco|slc=cê é louco|flw=tchau|tendi=entendi|memo=mesmo|p=para|" +
            "crl=caralho|crlh=caralho|krlh=caralho|carai=caralho|caraio=caralho|karalho=caralho|prr=porra|poha=porra|fdp=filho da puta|vtnc=vai tomar no cu|vtmnc=vai tomar no cu|tmnc=vai tomar no cu|" +
            "vsfd=vai se foder|plmdds=pelo amor de deus|pfvr=por favor|msg=mensagem|tds=todos|td=tudo|tdo=tudo|qlqr=qualquer|ctz=com certeza|obv=óbvio|qdo=quando|qto=quanto|mlr=melhor|mlk=moleque|" +
            "mn=mano|véi=mano|vei=mano|vey=mano|veyr=mano|wpp=whatsapp|rlx=relaxa|sqn=só que não|nd=nada|lgl=legal|sdd=saudade|ngc=negócio|bgl=negócio|dmr=demorou|fmz=firmeza|bjs=beijos|cpa=se pá|bapho=bafo|mó=muito|" +
            "omg=oh my god|omfg=oh my fucking god|ffs=for fuck's sake|fml=fuck my life|stfu=shut the fuck up|gtfo=get the fuck out|tf=the fuck|af=as fuck|asf=as fuck|idc=i don't care|idgaf=i don't give a fuck|" +
            "ily=i love you|ilysm=i love you so much|gn=good night|gm=good morning|hbu=how about you|wbu=what about you|wyd=what are you doing|hru=how are you|nvm=never mind|bc=because|cuz=because|ofc=of course|" +
            "lmk=let me know|jk=just kidding|np=no problem|ttyl=talk to you later|g2g=got to go|gtg=got to go|cya=see you|rly=really|srsly=seriously|ppl=people|dw=don't worry|wdym=what do you mean|ikr=i know right|" +
            "ngl=not gonna lie|tbh=to be honest|btw=by the way|imo=in my opinion|fr=for real|bf=boyfriend|gf=girlfriend|bff=best friend|abt=about|tmrw=tomorrow|istg=i swear to god|yk=you know|prolly=probably").Split('|').Select(pair => pair.Split('=')).ToDictionary(pair => pair[0], pair => pair[1]);

        /// <summary>The intents the model knows, in the order of intents.json.</summary>
        public readonly string[] intents;
        readonly float[] rarity = new float[Buckets], bias, scale;
        readonly sbyte[] weights;

        /// <param name="model">model.bytes: rarity of each bucket, then bias and scale of each intent (float32), then the weights (int8), bucket by bucket.</param>
        public WordReader(byte[] model, string[] intents)
        {
            this.intents = intents;
            int n = intents.Length;
            if (model.Length != 4 * (Buckets + 2 * n) + Buckets * n) throw new ArgumentException("the model and the intents do not match");
            bias = new float[n]; scale = new float[n]; weights = new sbyte[Buckets * n];
            Buffer.BlockCopy(model, 0, rarity, 0, 4 * Buckets);
            Buffer.BlockCopy(model, 4 * Buckets, bias, 0, 4 * n);
            Buffer.BlockCopy(model, 4 * (Buckets + n), scale, 0, 4 * n);
            Buffer.BlockCopy(model, 4 * (Buckets + 2 * n), weights, 0, weights.Length);
        }

        /// <summary>Lowercase, known characters only, chat shorthand written out and laughter removed; accents are kept.</summary>
        public static string Clean(string text)
        {
            var sb = new StringBuilder();
            foreach (char raw in (text ?? "").Normalize(NormalizationForm.FormC).ToLowerInvariant())
            {
                char c = raw == '\u2019' ? '\'' : raw;
                sb.Append(Allowed.IndexOf(c) >= 0 ? c : ' ');
            }
            return string.Join(" ", Word.Replace(sb.ToString(), WriteOut).Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries));
        }

        static string WriteOut(Match m)
        {
            if (Laugh.IsMatch(m.Value)) return "";
            string word = Stretched.Replace(m.Value, "$1"); // "heyyy" becomes "hey"
            return Shorthand.TryGetValue(word, out var full) ? full : word;
        }

        public static string NoAccents(string text) =>
            string.Concat(text.Normalize(NormalizationForm.FormD).Where(c => CharUnicodeInfo.GetUnicodeCategory(c) != UnicodeCategory.NonSpacingMark));

        /// <summary>Which of the buckets the message falls into.</summary>
        static SortedSet<int> Features(string text)
        {
            var found = new SortedSet<int>();
            string before = "^";
            foreach (Match m in Piece.Matches(NoAccents(Clean(text))))
            {
                found.Add(Bucket("w" + m.Value));
                string word = " " + m.Value + " ";
                for (int n = 3; n <= 5; n++)
                    for (int i = 0; i + n <= word.Length; i++) found.Add(Bucket(word.Substring(i, n)));
                found.Add(Bucket("b" + before + " " + m.Value));
                before = m.Value;
            }
            found.Add(Bucket("b" + before + " $"));
            return found;
        }

        static int Bucket(string piece)
        {
            uint h = 2166136261; // FNV-1a, 32 bits
            foreach (char c in piece) h = unchecked((h ^ c) * 16777619);
            return (int)((h ^ h >> 15) % Buckets);
        }

        /// <summary>Bucket and how much it says about the message. Rare pieces count more.</summary>
        public Dictionary<int, double> Vector(string text)
        {
            var found = Features(text);
            double length = 0;
            foreach (int k in found) length += (double)rarity[k] * rarity[k];
            length = Math.Max(Math.Sqrt(length), 1e-9);
            var vector = new Dictionary<int, double>();
            foreach (int k in found) vector[k] = rarity[k] / length;
            return vector;
        }

        /// <summary>The chance of each intent, in the order of intents. They add up to 1.</summary>
        public double[] Chances(string text)
        {
            int n = intents.Length;
            var p = new double[n];
            foreach (var part in Vector(text))
                for (int c = 0; c < n; c++) p[c] += part.Value * weights[part.Key * n + c];
            double whole = 0;
            for (int c = 0; c < n; c++) whole += p[c] = 1 / (1 + Math.Exp(-(p[c] * scale[c] + bias[c])));
            for (int c = 0; c < n; c++) p[c] /= whole;
            return p;
        }
    }
}
