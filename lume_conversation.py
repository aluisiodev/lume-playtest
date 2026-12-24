"""Python port of LumeConversation.cs, LumeIntentClassifier.cs and LumeRules.cs."""
import json
import re
import unicodedata

from nlp.word_reader import WordReader, clean, no_accents
from lume_notes import NoteRules, Notes, fold
from lume_privacy import mask

SHORT_ANSWERS = {word: answer for answer, words in {
    'Yes': 'yes|y|yeah|yep|yup|sure|of course|i do|okay|ok|please do|yes please|sim|s|ss|claro|quero|aham|uhum|pode|pode ser|com certeza|sim quero|lembro',
    'No': 'no|n|nope|nah|never|i dont|no way|no thanks|nao|nn|nem|nunca|nao quero|nao precisa|precisa nao|no need|de jeito nenhum',
    'Why': 'why|why not|how come|what do you mean|porque|por que|pq|como assim|por que nao|que outro jeito|que jeito|what other way|which way',
    'Who': 'whos there|who is there|who|who is it|quem e|quem ta ai|quem esta ai|quem',
    'More': 'another|another one|one more|tell me another|tell me another one|more|outra|mais uma|mais|conta outra|conta mais uma|fala outra',
}.items() for word in words.split('|')}
# Plain enough to get "yes what?" when she asked nothing. "ok" and "never" go to the model instead.
PLAIN_YES_OR_NO = set('yes y yeah yep yup sim s ss aham uhum no n nope nah nao nn'.split())


# The player may be talking about hurting themselves. Checked before anything else, on plain() text.
CRISIS = re.compile(
    r'\b((quero|queria|vou|penso em|pensei em|pensando em|vontade de) (me matar|me cortar|me machucar)|(quero|queria|penso em|vontade de) morrer|suicid(?!a squad|e squad)\w*|'
    r'(tirar|acabar com|dar fim n?a) (a )?(minha )?(propria )?vida|nao quero mais viver|queria estar mort[oa]|'
    r'(kill|killing) myself|(end|take|ending|taking) my (own )?life(?! insurance)|(?<!you )(want to|wanna) (die|hurt myself|cut myself)|'
    r'(hurting|cutting) myself|(cut|cutting) my (arms?|wrists?|thighs?)|cort(o|ei|ar|ando) (o meu |os meus |meus? |os? )?(bracos?|pulsos?)|wish i (was|were) dead|better off dead|self harm|(?<!\d )kms|'
    r'(to|gonna|might|will) kill (himself|herself|themselves)|'
    r'i (just |really |honestly )?(cant|cannot|can not) go on( like this| anymore| any more| any longer| living|$)|dont want to (exist|be alive|live anymore|live any more|wake up anymore)|(no reason|nothing) (left )?to live( for)?|point (in|of) living|(want to|wanna|going to|gonna|ready to) end it all|no way (forward|out) for me|(sentido|vontade) (em|de) viver|(sem|nao tenho( mais)?|perdi as?) (mais )?forcas? (pra|para) (continuar )?viv\w+|(everyone|everybody|they|family|friends|kids|world) (would be|will be|is|are|d be|be) better off without me|'
    r'nao (consigo|aguento|da) mais (pra |para )?(viver(?! sem)|(continuar|seguir)( assim| vivendo| desse jeito|$))|nao (quero|queria) (mais )?existir|(sem|nenhum) motivo (pra|para) viver|(melhor|melhores) sem mim|acab(o|ar) com (isso tudo|tudo isso)|'
    r'rather be dead|feel like dying|(fastest|easiest|quickest|painless) way to die|(she|he) wants to die|'
    r'(took|swallowed|taken) (too many|all (of )?(the|my)|(the|a) whole bottle of|a bunch of|a lot of) (my )?(pills|meds)|(quer|quis|vai|tentou) se matar|me mato(?! (pra|para|de|por|trabalhando|estudando|no|na))|'
    r'(jeito|forma|maneira) (mais )?(rapid[oa]|facil|sem dor) de morrer|nao mereco viver|vida nao vale a pena|que eu nao acorde|'
    r'tomei (todos os|todos|um monte de|muitos|varios) (os )?(meus )?(comprimidos?|remedios?)|remedios? (demais|de proposito)|com medo de (me machucar|fazer algo comigo))\b(?! (de|from|of) )(?! laughing)')
# Someone died: never a joke, whatever the model says. {who} is a person or an animal. On plain() text.
MOURNING = (
    r'\b(?:my|our|meus?|minhas?|noss[oa]s?) (?:\w+ ){0,3}?{who} (?:(?:just|is|are|was|were|has|have|both|already|recently|suddenly|sadly|now|he|she|it|they|ja|tambem|infelizmente|ele|ela) ){0,3}'
    r'(?:died|dead(?! (?:set|wrong|sure|certain|serious|against|broke|drunk|silent|quiet|easy|simple|boring|bored|beat|tired|asleep|to me)\b)|passed away|morreu|morreram|faleceu|faleceram)\b'
    r'(?! (?:of|de) (?:laugh\w*|shame|embarrassment|boredom|cringe|rir|rindo|sono|fome|vergonha|medo|susto|tedio|raiva|inveja|calor|frio|cansaco|saudades?|amores|ciumes?)\b)'
    r'(?! (?:tired|asleep|serious|laughing|inside|in the game|on level|no jogo|na fase|por dentro)\b)'
    r'|\b(?:buried|enterrei|enterramos) (?:my|our|o |a |meu|minha|nosso|nossa) ?(?:\w+ ){0,2}?{who}\b'
    r'|^(?!.*\b(?:{searching})\b).*\b(?:lost|perdi|perdemos) (?:my|our|o |a |meu|minha|nosso|nossa) ?(?:\w+ ){0,2}?{who}\b(?!{notLost})'
    r'|\b(?:my|our|meus?|minhas?|noss[oa]s?) (?:\w+ ){0,2}?{who} (?:just |already |ja )?(?:passed (?:in (?:his|her|their) sleep|(?:yesterday|today)$|(?:last|this) (?:night|week|month|year|spring|summer|fall|winter)|(?:a|\w+) (?:weeks?|months?|years?) ago)|se foi(?! embora| pra| para))\b'
    r'|\bput (?:my|our|the) (?:\w+ )?{who} (?:down|to sleep)\b')
# The same without the word "died": "minha irmã partiu ontem", "my dog didn't make it". Goes after MOURNING.
MOURNING += (
    r'|\b(?:my|our|meus?|minhas?|noss[oa]s?) (?:\w+ ){0,2}?{who} (?:(?:just|already|recently|sadly|finally|is|was|has|ja|tambem|infelizmente|finalmente|que|who|acabou|ta|esta|foi|isnt|not|no|nao) ){0,3}(?:'
    r'passed (?:on (?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|christmas|new years|thanksgiving|easter)\b(?! (?:\w*unch|dinner|school|mass|night|his|her))|(?:about |almost |over )?(?:a |an )?(?:couple of |couple |few |\w+ )?(?:days?|weeks?|months?|years?) ago|in (?:january|february|march|april|may|june|july|august|september|october|november|december|\d{4})|when i was|before i (?:was|could|got)|from (?:cancer|covid|\w+ cancer|an? )|peacefully|so suddenly|suddenly)'  # passed on sunday, passed from cancer
    r'|(?:didnt|did not|couldnt) (?:make it(?! (?:to(?! the hospital)|into|past|in time|on time|home|back|work|here|there|this|last|today|tonight|yesterday|for|up|on|at|out of|because|cause|again|either|easy|look|through (?:the|this|that) (?:level|round|raid|game|movie))\b)|pull through|survive(?:$| (?:it|and)\b| (?:the|his|her|their|a) (?:\w+ )?(?:surgery|operation|crash|accident|cancer|stroke|treatment|chemo|infection|illness|birth|attack|fire|trip|fall|night|winter)\b))'  # didn't make it, didn't survive
    r'|lost (?:his|her|their) (?:(?:long |brave )?(?:battle|fight) (?:with|to|against) (?:\w+ )?(?:cancer|illness|disease|covid|addiction|depression|leukemia|als|alzheimers|dementia|it$)|life(?! (?:savings|insurance|bar|points|in (?:the|this|that|a) (?:game|level|match|first)|on level)))'  # lost her battle with cancer, lost his life
    r'|killed (?:in (?:a|an|the) (?:\w+ )?(?:accident|crash|shooting|fire|war|attack|robbery|explosion)|by (?:a|an|the) (?:\w+ )?(?:driver|car|truck|bus|train|drunk|cop|robber))\b'  # was killed by a drunk driver
    r'|with us (?:any ?more|any longer)|longer with us|with (?:god|jesus|the lord|the angels)\b|in heaven(?! (?:when|whenever|every|right now|eating|because|with (?:this|these|that|his|her)))|crossed the rainbow bridge|got (?:his|her|their) wings'  # in heaven, crossed the rainbow bridge
    r'|partiu(?: num acidente\b| em um acidente\b|$| (?:ontem|hoje|(?:muito |tao |bem )?(?:cedo|nov[oa]|novinh[oa]|jovem)|de repente|sem se despedir|dess[ae]|dest[ae]|(?:faz|tem|ha) \w+|(?:ess|ness|n)[ea] (?:semana|mes|ano|manha|noite|madrugada)|semana passada|mes passado|ano passado|em (?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro|\d{4})|e (?:eu|a gente)|quando eu|antes de)\b(?! (?:de (?:onibus|carro|aviao|trem|moto|viagem)|(?:pra|para|pro)(?! melhor| outra))))'  # partiu ontem, partiu dessa pra melhor. Not: partiu pra cima, partiu o bolo
    r'|nao resistiu(?:$| (?:ontem|hoje|e (?:eu|a gente|morreu|faleceu|partiu|se foi|nos deixou)|(?:a|ao|aos) (?:\w+ )?(?:ferimentos?|cancer|tratamento|infarto|avc|parto|covid|virus|acidente|doenca|cirurgia|operacao|infeccao|pneumonia|queda|idade|tumor)|eu|a gente|to|estou|nem|foi|faz|tem|ha)\b)'  # nao resistiu, nao resistiu a cirurgia. Not: nao resistiu ao bolo
    r'|descansou(?:$| (?:(?:ontem|hoje)(?! (?:porque|pra|para|o dia|a tarde|bastante|bem|um|no|na)\b)|em paz|(?:n[ao]|n?ess[ae]) (?:madrugada|manha|noite)|de vez|(?:\w+ ){0,5}(?:sofr\w+|cancer|doenca))\b)'  # descansou ontem. Not: descansou o dia todo
    r'|vir(?:ou|aram) (?:um |uma )?(?:estrelinhas?|(?:anjinh[oa]s?|anjos?)(?! (?:de|da|do|pra|para|n[ao] (?!ceu)))|estrela (?:no|la no) ceu|estrela$)|(?:morar |para |pra |junto )?(?:com|de) (?:deus|papai do ceu)|(?:pro|para o) ceu\b(?! (?:de|quando (?!eu (?:tinha|era))|com ess[ea]))|mais (?:entre nos|com a gente(?! n[ao] ))|no ceu(?! (?:quando|da|de|comendo|azul|com (?!deus|jesus|os anjos|meu|minha)))'  # virou estrelinha, foi morar com Deus, ta no ceu
    r'|nos deixou(?:$| (?:ontem|hoje|cedo|semana passada|mes passado|ano passado|ness[ae]|ha|faz|em \d{4})\b(?! n[ao] ))'  # nos deixou ontem. Not: nos deixou esperando
    r'|perdeu a (?:(?:luta|batalha) (?:contra|pra|pro|para) (?:o |a |um |uma )?(?:cancer|doenca|covid|depressao|leucemia|vicio)|vida(?! (?:n[ao] (?!acidente|hospital|guerra|transito|estrada|rua|mar|enchente|pandemia)|extra)))\b'  # perdeu a luta contra o cancer, perdeu a vida
    r')'
    r'|\b(?:my|our) (?:\w+ ){0,2}?{who}s? (?:funeral|wake|ashes|memorial service)\b|\b(?:velorio|enterro|cremacao|cinzas|missa de setimo dia) d[oae] (?:meu|minha|noss[oa]) (?:\w+ )?{who}\b'  # grandpa's funeral, velorio do meu avo
    r'|\b(?:lost|losing) (?:him|her|them|my (?:\w+ )?{who}) (?:to (?:\w+ )?(?:cancer|covid|illness|suicide|leukemia|addiction|overdose)|in (?:a|an) (?:\w+ )?(?:accident|crash|fire))\b|\bperd(?:i|emos|eu) (?:ele|ela|(?:o |a )?(?:meu |minha )?{who}) (?:(?:num|em um|n[oa]|pr[oa]|para [oa]) )(?:acidente|cancer|covid|incendio|doenca|parto|depressao)\b|\b(?:cancer|covid|leukemia|alzheimers|aids|leucemia|infarto|avc) (?:took|killed|claimed|levou|matou) (?:o |a )?(?:my|our|meu|minha|noss[oa]) (?:\w+ )?{who}\b'  # lost her to cancer, perdi ele num acidente
)
PUT_TO_REST = (
    r'|\b(?:say goodbye to|sacrificar|eutanasiar) (?:a |o )?(?:my|our|meu|minha|noss[oa]) (?:\w+ )?{who}(?! (?:at the airport|at school))\b'  # a pet at the vet
)
LOST_PREGNANCY = (
    r'\b(?:i|we|she|{who}) (?:\w+ )?(?:(?:had|have had|having|suffered|went through) (?:a|an|another|two|three|my|our) (?:\w+ )?(?:miscarriages?|stillbirth)(?! of)|miscarried)\b|\b(?:my|our) miscarriages?\b|\b(?:since|after) the miscarriage\b|\b(?:meu|depois do|desde o) aborto\b|\bstillborn\b|\blost (?:the|my|our) (?:baby|pregnancy)\b(?! (?:weight|fat|monitor|shower|photos?|teeth|tooth|name|bottle|blanket|fever))|\b(?:tive|teve|tivemos|sofri|sofreu|sofremos) (?:um |outro )?aborto\b|\bperd(?:i|eu|emos) (?:o |a |meu |minha |noss[oa] )?(?:nenem|gravidez|gestacao)\b'  # a pregnancy that ended. Not: miscarriage of justice, the baby weight
)
PEOPLE = (
    r'(?:grand(?:pa|ma|father|mother|parents?|son|daughter)|step(?:dad|father|mom|mother|brother|sister|son|daughter)|neighbou?r|roommate|classmate|coworker|colleague|teacher|partner|granny|nana|mom|mum|mother|dad|father|parents?|brother|sister|son|daughter|baby|uncle|aunt|cousin|nephew|niece|wife|husband|boyfriend|girlfriend|friend|'
    r'avos?|vos?|vovos?|mae|pai|pais|irmaos?|irmas?|filh[oa]s?|ti[oa]s?|prim[oa]s?|esposa|marido|namorad[oa]|amig[oa]s?|sogr[oa]|padrasto|madrasta|sobrinh[oa]|bebe|avozinh[oa]|vizinh[oa]|colega|professora?|cunhad[oa]|net[oa]|padrinho|madrinha)')
ANIMALS = (
    r'(?:dog|doggo|puppy|cat|kitty|kitten|fish|goldfish|hamster|bird|parrot|rabbit|bunny|turtle|horse|guinea pig|pet|'
    r'cachorr\w+|gat[oa]s?|gatinh[oa]s?|peix\w+|passar\w+|papagaio|coelh[oa]|tartaruga|calopsita|cavalo|bichinh[oa])')
# "i lost my dad" is a loss, unless the words right after it say otherwise: "at the mall", "to another guy", "de vista".
NOT_LOST = (
    r' (?:(?:at|in|on) (?:the|a|this|that) (?:\w+ )?(?:mall|market|store|supermarket|park|beach|airport|station|concert|fair|zoo|party|festival|museum|'
    r'crowd|forest|woods|parking lot|maze|game|street|subway|bus|train|city|walk)|n(?:o|a|um|uma|esse|essa) (?:mercado|supermercado|shopping|loja|feira|'
    r'parque|praia|aeroporto|rodoviaria|show|festa|multidao|metro|museu|rua|centro|jogo|fase|labirinto|passeio|onibus)|de vista|again|somewhere|downtown|'
    r'to (?:another|some|other) (?:man|men|guy|guys|woman|women|girl|dude)|(?:pra|para) (?:outr[oa]|um cara)|lists?|requests?|zone|teeth|tooth|toys?|collar|'
    r'leash|keys?|phone|food|bowl|bottle|photos?|pictures?)\b')
# Someone who can still be found. People grieve with "i keep looking for him", so only a pet counts as missing for that.
SEARCHING_PERSON = (
    r'(?:have you seen|help (?:me|us) (?:to )?(?:find|look for)) (?:him|her|them)|(?:and|then|but) (?:then )?(?:i )?found (?:him|her|them)(?! dead| gone)|'
    r'viu el[ea]s?|ajuda a (?:achar|encontrar|procurar)')
SEARCHING_PET = SEARCHING_PERSON + (
    r'|have you seen|look\w* for|(?:cant|couldnt|to|me|us) find (?:him|her|it|them|my)|ran away|escaped|posters?|(?:on|for) finding|(?:ach|encontr|'
    r'procur)\w+ (?:el[ea]s?|por)|procurando|fugiu|escapou|sumiu|viu (?:meu|minha)')
PERSON_DIED, PET_DIED = (re.compile((MOURNING + more).replace('{who}', who).replace('{searching}', searching).replace('{notLost}', NOT_LOST))
                         for who, searching, more in ((PEOPLE, SEARCHING_PERSON, '|' + LOST_PREGNANCY), (ANIMALS, SEARCHING_PET, PUT_TO_REST)))
# The player lost someone to suicide. Words like "movie" only rule out "he" and "she": for family and friends, when in doubt, help.
FICTION = r'story|movie|film|game|book|show|series|episode|anime|season|boss|villain|character|filme|jogo|livro|serie|episodio|novela|temporada|vilao|vila|personagem|historia'
LOST_TO_SUICIDE = re.compile(
    r'^(?:.*\b(?:my|our|meus?|minhas?|noss[oa]s?) (?:\w+ ){0,3}?' + PEOPLE + r'|(?!.*\b(?:' + FICTION + r')\b)(?:yesterday |today |ontem |hoje )?(?:he|she|ele|ela)) (?:\w+ ){0,3}?'
    r'(?:(?:killed|hanged|hung|shot) (?:himself|herself|themselves)|(?:ended|took|taken) (?:his|her|their) own life|se matou|se mataram|se enforcou|se suicidou|tirou a propria vida)\b(?! (?:in the foot|laughing|trying|de|pra|para)\b)')


def in_crisis(text):
    """The player may be in danger, or lost someone to suicide. On plain() text."""
    return bool(CRISIS.search(text) or LOST_TO_SUICIDE.search(text))
STAYS_ON_TOPIC = 3  # a message is more likely to be about the same topic as her last line
ASK_WHICH_TOPIC = .1  # a guess this weak becomes "is it about {a} or {b}?"
SURE = .3  # below this, a short question that repeats her words is about her words
QUICK_TOPICS = {'Unknown', 'Greeting', 'Goodbye', 'Crisis', 'Thanks', 'Testing', 'Agree', 'Refuse', 'Reaction', 'Swear', 'Understood'}
GREETINGS_ARE_OVER = 3  # messages. After these, "boa noite" is a goodbye
GOOD_NIGHT = re.compile(r'\bboa noite(?: lume)?$')
STILL_SAD = 3  # messages after a loss without jokes. Fewer after other sad things
KIND_WORDS = {'Thanks', 'Love', 'Hug', 'Friendship', 'Compliment', 'CareForLume', 'Goodbye', 'Sleep', 'Greeting', 'Understood', 'Agree', 'Refuse', 'Laugh', 'Apology'}  # these keep their own answers on a sad day
LAUGHS = re.compile(r'\b(k{3,}|(ha|he|hua|rs){2,}\w*|lo+l|lmao|lmfao|rofl|zueira|zuera|zoeira|brincadeira|brinks|jk|kidding)\b')
SURE_ABOUT_THEM = .6  # below this, "he is so messy" is about him, whatever the model says
SURE_ON_A_SAD_DAY = .5
SAME_QUESTION = .6  # how alike two questions are when they are the same one
ASKED_TOO_OFTEN = 2  # times before this one
ASKED_AGAIN_ON_PURPOSE = {'Joke', 'Perform', 'Math', 'Repeat'}
BRINGS_UP_EVERY = 5  # messages between two notes she brings up by herself
AGAIN_AFTER = 3  # messages before "you told me that before"
LONGEST_QUOTE = 70
NOT_JUST_A_NAME = .6  # "luna" is the pet's name, "goodbye" is not
ALWAYS_NOTED = {'named', 'favorite', 'pet', 'home', 'job', 'study', 'plan'}
NOTED_TOO = {'Likes', 'Pets', 'Family', 'Boss', 'Jobs', 'WorkHelp', 'Interview'}  # the new fact says more than her general lines about these
TALKS = {'Tells', 'TellsBad', 'TellsGood', 'TellsHer', 'Word', 'Unknown'}  # not a question or an order
MAYBE_CRISIS, BEST_IS_CRISIS = .18, .1  # lower than for other intents: offering help by mistake is better than joking by mistake

# "my name is Ana". One word, and only words that can be a name.
NAME = re.compile(r"\b(?:me chamo|meu nome (?:é|e)|(?:pode|podes) me chamar de|(?:meus amigos|todo mundo) (?:me chamam|me chama) de|my name is|(?:my|the) name'?s|(?:you can|just) call me|(?:friends|everyone|everybody|people) calls? me) (?:o |a )?([^\W\d_][^\W\d_'\-]{1,19})", re.I)
NOT_A_NAME = re.compile(
    r'(nao|not|none|nenhum|qual|what|quem|who|que|como|how|um|uma|an|the|so|really|very|muito|bem|tao|segredo|secret|mesmo|ainda|still|igual|'
    r'important|importante|irrelevante|irrelevant|feio|ugly|bonito|estranho|strange|weird|dificil|hard|comum|common|legal|cool|you|voce|your|seu|tua|mine|meu|later|depois|when|quando|'
    r'hitler|adolf|nazi|nigg\w*|fag\w*|cunt|dick|cock|pussy|bitch|fuck\w*|shit\w*|puta|puto|buceta|caralho|porra|cu|cuzao|merda|piroca|pinto|rola|viado|macaco)')  # these go to the model like any message

NUMBER_WORDS = {word: str(n) for words in ('zero um dois tres quatro cinco seis sete oito nove dez', 'zero one two three four five six seven eight nine ten')
                for n, word in enumerate(words.split())}
SUM = re.compile(
    r"(?P<cue>(?:e |ok |and |so )?(?:quanto e|quanto da|quanto que e|quanto fica|quantos sao|calcula|how much is|what is|what's|whats|solve|calculate) )?"
    r'(?P<a>\d{1,4}) ?(?P<sign>\+|\*|x|-|/|mais|menos|vezes|dividido por|plus|minus|times|divided by) ?(?P<b>\d{1,4}) ?(?P<equals>=)?[ ?!.]*')
SIGNS = {'mais': '+', 'plus': '+', 'menos': '-', 'minus': '-', 'vezes': '*', 'times': '*', 'x': '*', 'dividido por': '/', 'divided by': '/'}

# Messages without a single word.
HEARTS = '❤♥💕💖💗💘💙💚💛🧡💜🖤🤍🤎💞💓💝💋😍🥰😘🤗'
SMILEYS = {smiley: intent for intent, smileys in {
    'Love': HEARTS, 'Laugh': '😂🤣😹😆😅😄😁', 'Sadness': '😢😭😞😔💔☹🙁😿😥😓', 'Insult': '😡🤬🖕😠', 'Greeting': '👋', 'Agree': '👍👌🤝', 'Refuse': '👎',
}.items() for smiley in smileys}
TYPED_SMILEY = re.compile(r"[:;=xX8][-']?([)\](\[dDpPoO3/|*]+)")

# When the model does not know, she answers the kind of question, or gives back one of the player's own words. All on plain() text.
OPENING = r'^(?:(?:and|so|but|ok|hey|lume|e|mas|entao|ei|oi|ai|tipo|mano|cara|nossa|puts|eita|meu deus|puta que pariu|porra|caralho|oh my god|bro|dude|bruh|damn|fuck|shit) )*'
KINDS = [(kind, re.compile(OPENING + r'(?:' + words + r')\b')) for kind, words in (
    ('AskHowMany', r'how (?:many|much|old|long|far|tall|big|fast|deep|high|heavy)|quant[oa]s?|qual (?:a |o )?(?:altura|tamanho|peso|velocidade|distancia|idade|populacao|preco|valor)'),
    ('AskHow', r"how (?:do|to|can|does|did|would|should)|(?:(?:can|could) you )?(?:show|teach|tell) me how|(?:o )?como|me ensina|passo a passo"),
    ('AskWhy', r'why|how come|por que|pq'),
    ('AskWho', r'who|whos|whose|quem|de quem|com quem|pra quem'),
    ('AskWhen', r'when|whens|what (?:day|date|time|year|month)|quando|que (?:dia|horas|ano|mes)|desde quando|ate quando'),
    ('AskWhere', r'where|wheres|onde|aonde|de onde|pra onde|cade'),
    ('AskFor', r'(?:(?:can|could|will|would) (?:you|u) |please |por favor |por favor me |now |agora |me |voce |pode |poderia |consegue )*(?:write|rewrite|reply as|tell me (?:the|more|a|about)|expand|elaborate|provide|translate|make|create|give me|list|name|recommend|suggest|solve|convert|summarize|fix|generate|build|draw|find|search|'
               r'faz(?! (?:\w+ ){1,3}(?:anos?|mes|meses|dias?|semanas?|horas?|tempo))|faca|fazer|escreve|escreva|escrever|reescreva|reescrever|conte|envie|sugira|dar|traduz|traduza|cria|crie|da|lista|liste|cita|cite|recomenda|recomende|indica|indique|resolve|resolva|calcula|converte|resume|resuma|corrige|corrija|gera|gere|procura|pesquisa)'),
    ('AskWhat', r'(?:(?:in|for|to|with|from|of|em|de|no|na|com|por|pra|para|a) )?(?:what(?! an? )|which|que|qual|quais)|whats|define|explain|describe|o que|explica|explique|me explica|defina|descreva'),
)]
# Not even that: she reacts to the shape of the sentence, like "tell me", "i lost it" or "you never". All on plain() text.
QUESTION = re.compile(OPENING + r'(?:'
    r'(?:do|does|did|is|are|am|was|were|can|could|will|would|should|have|has|had|isnt|arent|dont|doesnt|didnt|wont|cant) (?:you|u|its?|this|that|'
    r'these|those|he|she|they|i|we|there|the|my|your|any\w+|some\w+|every\w+)|sera|tem como|da pra|e verdade|e possivel|(?:voce|vc|ce|tu) (?:ja|'
    r'sabe|sabia|acha|quer|gosta|consegue|pode|lembra|sente|percebeu|reparou)'
    r')\b')  # asks without a question mark
ORDER = re.compile(OPENING + r'(?:'
    r'(?:por favor |please |just |now |agora |nao |dont |do not |never |ja |me |se )*(?:look|listen|tell|say|come|go|stop|quit|leave|let(?! me|'
    r' him| her)|try|open|close|turn|show|give|keep|hold|wait|put|take|get|bring|answer|talk|speak|move|start|finish|help|do (?:it|this|that|all|'
    r'both)|be|calm|relax|shut|cancel|promise|remember|forget|think|imagine|guess(?! i)|watch|send|read|play|pick|choose|check|act|behave|pretend|'
    r'olha|olhe|escuta|escute|ouve|fala|fale|diz|diga|conta|vem|venha|para(?: de| com| agora| ai|$)|pare|deixa|deixe|tenta|tente|abre|abra|fecha|'
    r'feche|liga|ligue|desliga|desligue|apaga|apague|cancela|cancele|acende|acenda|mostra|mostre|espera|espere|bota|bote|poe|ponha|coloca|coloque|'
    r'pega|pegue|traz|traga|responde|responda|mexe|mexa|comeca|comece|termina|ajuda|ajude|fica|fique|seja|promete|prometa|lembra|lembre|esquece|'
    r'esqueca|pensa|pense|imagina|imagine|adivinha|adivinhe|veja|manda|mande|leia|escolhe|escolha|confere|confira|age|finge|finja|volta|volte|sai|'
    r'saia|some|suma|faz(?! (?:\w+ ){1,3}(?:anos?|mes|meses|dias?|semanas?|horas?|tempo))|tira|tire|muda|mude|cobre|cubra|vai (?:la|embora|devagar|com calma))|chega de|enough|(?:please |just )*(?:dont|'
    r'do not) (?!know|care|want|like|think|have|feel|need|get|believe|understand|remember|see)\w+'
    r')\b')  # tells her to do something
ABOUT_HER = re.compile(OPENING + r'(?:'
    r'you|youre|youve|youd|youll|your|u|ur|voce|vc|vcs|ce|tu|seu|sua|seus|suas|lume'
    r')\b')  # the sentence starts with her
SAYS_YOU = re.compile(r'\b(?:'
    r'you|youre|youve|youd|youll|your|yours|yourself|u|ur|lume|voce|vc|vcs|ce|tu|te|ti|seu|sua|seus|suas|contigo'
    r')\b')  # she is in the sentence
ABOUT_MYSELF = re.compile(r'\b(?:'
    r'i|im|ive|id|ill|my|me|we|our|us|eu|meus?|minhas?|mim|comigo|nos|noss[oa]s?|a gente|tou|estou|estava|tava|fui|fiz|vou|tive|tenho|quero|'
    r'queria|preciso|precisava|acho|sei|comi|vi|li|bati|perdi|consegui|dormi|sonhei|\w{3,}ei|gosto|odeio|amo|adoro|moro|trabalho|sinto|penso|'
    r'durmo|posso|nao (?!muito|tanto|mesmo)\w{3,}o|^to'
    r')\b')  # the player is in the sentence. Portuguese often leaves "eu" out, so the verb counts too
BAD_NEWS = re.compile(r'\b(?:'
    r'sad|tired|exhausted|cry|crying|cried|tears?|tearing|lost|lose|losing|broke|broken|pain|hurts?|bad|badly|worse|worst|awful|terrible|horrible|'
    r'sick|dizzy|hospital|alone|lonely|hate|angry|mad|trouble|problems?|worried|nervous|anxious|stressed|stress|fault|guilty|fired|jail|debt|late|'
    r'forgot|scared|afraid|fear|overtime|dumped|wrong|failed|fail|failing|missed|flunked|died|sucks|annoying|mess|stuck|cant (?:take|stand|sleep|'
    r'stop|do)|heart attack|tristes?|cansad[oa]|cansei|exaust[oa]|chor\w+|perdi|perdeu|perdemos|perdendo|tirei zero|nota baixa|reprov\w+|'
    r'mandaram embora|errad[oa]|errei|quebrou|quebrei|quebrad[oa]|dor|dores|doi|doendo|ruim|ruins|pior|pessim[oa]|horrivel|mal|doente|tont[oa]|'
    r'sozinh[oa]|odeio|odio|raiva|saco|droga|problemas?|preocupad[oa]|nervos[oa]|ansios[oa]|estress\w+|culpa|demitid[oa]|demitiram|pres[oa]|'
    r'dividas?|devendo|atrasad[oa]|esqueci|infelizmente|nao aguento|nao consigo|nao suporto|susto|treco|medo|acabou|tarefas|hora extra|bagunca|'
    r'falta|sofr\w+|fracass\w+|falhei|falhou|bronca|brig(?:a|as|am|ou|aram|amos|ando)|(?:always|keep|they|were) (?:fight|fighting|fought|arguing)|(?:fought|argued|arguing|had a fight) with|not good|not great|nada bom|nada bem'
    r')\b')  # something is wrong
GOOD_NEWS = re.compile(r'\b(?:'
    r'won|passed|happy|glad|loved|liked|great|perfect|awesome|finally|finished|lucky|excited|proud|vacation|weekend|amazing|good news|so good|'
    r'went well|had fun|beautiful|wonderful|it worked|consegui|conseguimos|ganhei|ganhou|ganhamos|passei|feliz|alegre|adorei|amei|gostei|otim[oa]|'
    r'perfeit[oa]|maravilh\w+|que legal|que bom|muito bom|boa noticia|terminei|finalmente|sorte|lind[oa]|animad[oa]|orgulh\w+|ferias|sexta|'
    r'deu certo|funcionou'
    r')\b')  # something went well
NOT_GOOD = re.compile(r'\b(?:'
    r'not|dont|didnt|doesnt|isnt|wasnt|never|no|without|cant|couldnt|nao|nunca|nem|sem|nenhum\w*'
    r')\b')  # turns the good news around
HARD_TIMES = re.compile(r'\b(?:'
    r'cancer|tumou?r|hospital|icu|surgery|stroke|heart attack|coma|robbed|mugged|assaulted|car accident|crashed (?:my|the|our) car|ran away|'
    r'(?:yelled|screamed|shouted) at me|hit me(?! with| up)|beat me(?! at| in| to)|(?:fight|fought) with (?:my|our)|uti|cirurgia|avc|infarto|internad[oa]|operad[oa]|assaltad[oa]|'
    r'assaltaram|roubaram|me roubou|acidente|bati o carro|bateram no meu carro|fugiu|(?:gritou|gritaram|brigou|brigaram) comigo|me bateu|'
    r'bateu em mim|briguei com (?:meu|minha|o meu|a minha)'
    r')\b')  # with ABOUT_MYSELF: serious news about the player's life
LISTENS = {'Sadness', 'PetLoss', 'Worry', 'Boss', 'News', 'PlayerAngry', 'Betrayed'}  # topics that already take serious news seriously
BECAUSE = re.compile(OPENING + r'porque\b')
HEAVY = re.compile(
    r'\b(abus(?:ed?|ive|o|ou|ad[ao])|rap(?:ed?|ist)|molest\w*|assault\w*|(?:beats?|beaten|hits?|hurts) me|cancer|tumou?r|chemo\w*|died|dying|dead|death|funeral|murdered|(?:killed|lost) (?:my|his|her|him|himself|herself)|miscarriage|overdos\w*|addict\w*|'
    r'bull(?:y|ied|ying)|harass\w*|hospice|estupr\w*|violentad[oa]|me bat(?:e|eu|ia|em)|quimio\w*|morreu|faleceu|morte d[aeo]|velorio|enterro|assassin\w*|mataram|viciad[oa]|assedi\w*|derrame|aborto)\b')
ABOUT_THEM = re.compile(r'\b(i|im|ive|my|me|we|our|eu|meus?|minhas?|nos|noss[oa]s?|gente)\b')
NOT_REPEATED = re.compile(r'\b(hitler|adolf|nazi\w*|nigg\w*|fag\w*|retard\w*|cunt\w*|dicks?|cocks?|puss(?:y|ies)|bitch\w*|fuck\w*|shit\w*|whores?|sluts?|rap(?:e|ist)\w*|porn\w*|sex\w*|nudes?|put[ao]s?|bucet\w*|caralh\w*|porra|cuz\w*|merda|pirocas?|viad\w*|macacos?|estupr\w*|pedo\w*|fod\w*|fud\w*|cu|cacete|arrombad\w*|bosta|crap\w*|damn\w*|\w*asses|\w*ass|asshole\w*|bastard\w*|wank\w*|twat\w*)\b')
LIKE_A_VERB = re.compile(r'(ing|ed|ly|ando|endo|indo|mente|[aei]r|[eo]u|[aei]ram|[aei]va|ado|ada)$')
BEFORE_A_THING = set('the a an my your this that these those some our his her their o os as um uma uns umas meu minha meus minhas seu sua seus suas esse essa este esta aquele aquela do da dos das no na nos nas pelo pela ao num numa'.split())


def plain(text):
    out = ''
    for c in unicodedata.normalize('NFD', text.lower()):
        if unicodedata.category(c) == 'Mn' or c in "'\u2019":
            continue
        out += c if c.isalnum() else ' '
    return ' '.join(out.split())


def name_in(message):
    """The name the player just gave, or None."""
    m = NAME.search(message.replace('\u2019', "'"))
    return m[1][0].upper() + m[1][1:].lower() if m and not NOT_A_NAME.fullmatch(plain(m[1])) else None


def sum_in(message):
    """The result of a simple sum as text, 'zero' when it divides by zero, or None."""
    text = re.sub(r'[a-z]+', lambda m: NUMBER_WORDS.get(m[0], m[0]), no_accents(message.lower()).replace('\u2019', "'").strip())
    m = SUM.fullmatch(text)
    if not m or (m['sign'] in 'x-/' and not m['cue'] and not m['equals']):  # "7x1", "24/7" and "9-5" are not questions
        return None
    a, b, sign = int(m['a']), int(m['b']), SIGNS.get(m['sign'], m['sign'])
    if sign != '/':
        return str(a + b if sign == '+' else a - b if sign == '-' else a * b)
    if b == 0:
        return 'zero'
    cents = (a * 200 // b + 1) // 2  # two decimals, rounded half up
    return f'{cents // 100}.{cents % 100:02}'.rstrip('0').rstrip('.')


def kind_of(message, common):
    """(topic, word) for a message the model did not know. word is the one she gives back; common holds the ones not worth it."""
    text = plain(clean(message))
    if HEAVY.search(text) and ABOUT_THEM.search(text) and '?' not in message:
        return 'Heavy', None
    for kind, opening in KINDS:
        if opening.search(text):
            return kind, None
    if NOT_REPEATED.search(text):
        return 'Unknown', None
    asks = '?' in message
    if asks and BECAUSE.search(text):
        return 'AskWhy', None
    if not asks and ORDER.search(text):
        return 'Order', None
    if asks or QUESTION.search(text):
        return 'AskHer' if SAYS_YOU.search(text) else 'AskIf', None
    if len(text.split()) > 2 or ABOUT_MYSELF.search(text):
        if BAD_NEWS.search(text) or (GOOD_NEWS.search(text) and NOT_GOOD.search(text)):
            return 'TellsBad', None
        if ABOUT_HER.search(text) or (SAYS_YOU.search(text) and not ABOUT_MYSELF.search(text)):
            return 'TellsHer', None
        if GOOD_NEWS.search(text):
            return 'TellsGood', None
        if ABOUT_MYSELF.search(text):
            return 'Tells', None
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)*", clean(message))
    good = [w for w in words if 4 <= len(w) <= 16 and "'" not in w and plain(w) not in common]
    good = [w for w in good if not LIKE_A_VERB.search(plain(w))] or good
    after = [w for before, w in zip(words, words[1:]) if plain(before) in BEFORE_A_THING and w in good]
    return ('Word', after[0] if after else max(good, key=len)) if good else ('Unknown', None)


def wordless(message):
    """The topic of a message made only of smileys or punctuation, or None when it has words."""
    text = message.strip()
    if re.fullmatch(r'(<3+ *)+|s2', text, re.I):
        return 'Love'
    m = TYPED_SMILEY.fullmatch(text)
    if m:
        return 'Laugh' if m[1][0] in 'dD' else 'Sadness' if m[1][0] in '([/' else 'Emoji'
    if any(c.isalnum() for c in text):
        return None
    found = next((SMILEYS[c] for c in text if c in SMILEYS), None)
    if found:
        return found
    if '?' in text:
        return 'Repeat'
    return 'Emoji' if any(ord(c) > 0x2100 for c in text) else 'Silence'


def foreign(message):
    """Mostly written in another alphabet."""
    letters = [c for c in no_accents(message.lower()) if c.isalpha()]
    return 2 * sum(not 'a' <= c <= 'z' for c in letters) > len(letters)


def alike(a, b):
    """How many words two texts share, from 0 to 1."""
    return sum(value * b.get(k, 0) for k, value in a.items())


class Brain:
    """The parts every player shares: the word reader and the lines."""

    def __init__(self, folder):
        self.reader = WordReader(folder + '/nlp/model.bytes', folder + '/nlp/intents.json')
        self.intents = self.reader.intents
        with open(folder + '/lume_lines.json', encoding='utf8') as f:
            lines = json.load(f)
        self.lines = [dict(l, after=l['after'].split('|') if l.get('after') else []) for l in lines['lines']]
        self.common_words = set(lines['commonWords'].split())
        self.topics = {t['intent']: t for t in lines['topics']}  # the ones she can ask about: "is it about {a} or {b}?"
        self.vectors = {}
        self.note_rules = NoteRules(folder + '/lume_notes.json')

    def vector(self, line, language):
        key = line['id'], language
        if key not in self.vectors:
            self.vectors[key] = self.reader.vector(line[language])
        return self.vectors[key]

    def classify(self, message, talking_about=None):
        p = self.reader.chances(message)
        crisis = p[self.intents.index('Crisis')]
        if talking_about in self.intents and talking_about not in QUICK_TOPICS:
            i = self.intents.index(talking_about)
            p[i] = min(1.0, p[i] * STAYS_ON_TOPIC)
        order = sorted(range(len(p)), key=lambda i: -p[i])
        best = order[0]
        first, second = [i for i in order if self.intents[i] != 'Unknown' and self.intents[i] in self.topics][:2]
        return dict(guess=self.intents[best], score=p[best], first=self.intents[first], second=self.intents[second], first_score=p[first], crisis=crisis)


class Conversation:
    """One player."""

    def __init__(self, brain):
        self.brain, self.said, self.last = brain, set(), None
        self.unsure, self.told_about_care = 0, False
        self.last_text = None
        self.repeated = False  # her last reply was already a repetition
        self.name = None  # what the player asked to be called
        self.notes = Notes(brain.note_rules)  # what the player told her in this conversation
        self.questions = []  # (topic, message), the last ones
        self.brought_up = 0  # the message in which she last brought up a note

    def line(self, line_id):
        return next(l for l in self.brain.lines if l['id'] == line_id)

    def answer_to_last(self, answer):
        """Her follow-up when her last line has one for this answer."""
        return next((l for l in self.brain.lines if self.last and l['parent'] == self.last['id'] and l['answer'] == answer), None)

    def open(self, portuguese):
        """The line on the screen before the player writes anything."""
        return self.say(self.line('Opening'), portuguese, None)

    def heard(self, line_id, text):
        """A line that did not come from reply(), like the game's script. The player may answer it. Her follow-ups have it as their parent."""
        self.last = dict(id=line_id, intent='Unknown')
        self.last_text, self.repeated = text, False

    def reply(self, message, portuguese):
        """Returns (line, text, reading). reading is None when the model was not needed."""
        self.notes.turn += 1
        line, out, reading = self.answer(message, portuguese)
        if line['intent'] not in ('Private', 'Crisis'):
            self.notes.write(message, line['intent'])
        return line, out, reading

    def answer(self, message, portuguese):
        text = plain(message)
        if in_crisis(text):
            return self.support(portuguese, None)
        symbols = wordless(message)
        short = text if text in SHORT_ANSWERS else re.sub(r'(.)\1+', r'\1', text)  # "simm", "nooo"
        answer = {'Agree': 'Yes', 'Refuse': 'No'}.get(symbols) or SHORT_ANSWERS.get(short)
        line = answer and self.answer_to_last(answer)
        if not line and not symbols and (short in PLAIN_YES_OR_NO or answer == 'Why'):
            line = self.next_of([l for l in self.brain.lines if l['intent'] == 'Loose' and l['answer'] == answer])
        if line:
            self.unsure = 0
            return self.say(line, portuguese, None)
        if symbols == 'Repeat' and self.last_text:
            return self.repeat(portuguese, None)
        if symbols:
            return self.say(self.next_line(symbols), portuguese, None)
        if foreign(message):
            return self.say(self.next_line('Languages'), portuguese, None)
        if not clean(message):
            return self.say(self.next_line('Laugh'), portuguese, None)

        if mask(message) != message:
            self.unsure = 0
            return self.say(self.next_line('Private'), portuguese, None)

        r = self.brain.classify(message, self.talking_about(message))
        intent = r['guess'] if r['score'] >= self.brain.reader.min_score else 'Unknown'
        if answer == 'More' and self.last and self.last['intent'] in self.brain.intents:
            intent = self.last['intent']
        if r['crisis'] > MAYBE_CRISIS or r['crisis'] >= max(r['score'], BEST_IS_CRISIS):
            return self.support(portuguese, r)
        fact = self.notes.hear(message)
        name, result = name_in(message), sum_in(message)
        works_there = fact and fact['kind'] == 'job'  # "i work at a hospital" is no bad news
        asked = self.notes.asked(message)
        in_context = asked and self.remember(*asked, portuguese)
        if in_context:
            pass
        elif PERSON_DIED.search(text) or PET_DIED.search(text):
            intent, name = 'Sadness' if PERSON_DIED.search(text) else 'PetLoss', None
            self.notes.mourn()
            self.notes.sad_until = self.notes.turn + STILL_SAD
        elif intent not in LISTENS and HARD_TIMES.search(text) and ABOUT_MYSELF.search(text) and not works_there:
            intent, name = 'Worry', None
            self.notes.sad_until = self.notes.turn + STILL_SAD - 1
        elif name:
            self.name = name
            if intent not in ('Sadness', 'Worry'):
                intent = 'MyName'
        elif result:
            intent = 'MathZero' if result == 'zero' else 'Math'
        elif intent in ('Greeting', 'Unknown') and GOOD_NIGHT.search(text) and (self.notes.turn > GREETINGS_ARE_OVER or len(text.split()) > 4):
            intent = 'Sleep'
        elif intent == 'AskName' and not (self.notes.pointer and '?' not in message) or (intent == 'Memory' and self.last and self.last['intent'] == 'MyName'):  # "will you remember it?"
            intent = 'AskName' if self.name else 'NoName'
        else:
            in_context = self.in_context(message, intent, r['score'], fact, portuguese)
            if not in_context and (intent == 'Unknown' or r['score'] < SURE) and '?' in message and self.echoes(text):
                intent = 'Echo'
        if in_context:
            self.unsure = 0
            topic, words, about = (*in_context, message)[:3]
            self.say(self.next_line(topic, about, portuguese), portuguese, r)
            for mark, word in words.items():
                self.fill('{' + mark + '}', word)
            return self.last, self.last_text, r
        if intent == 'Unknown':
            kind, word = kind_of(message, self.brain.common_words)
            if kind == 'Heavy':
                self.notes.sad_until = self.notes.turn + STILL_SAD
            ask = self.unsure == 0 and kind in ('Word', 'Unknown') and r['guess'] == r['first'] and r['first_score'] > ASK_WHICH_TOPIC
            self.unsure += 1
            line, out, r = self.say(self.line('Unsure1') if ask else self.next_line(kind, message, portuguese), portuguese, r)
            if word:
                out = self.fill('{word}', word)
            if ask:
                key = 'pt' if portuguese else 'en'
                out = self.fill('{a}', self.brain.topics[r['first']][key])
                out = self.fill('{b}', self.brain.topics[r['second']][key])
            return line, out, r

        self.unsure = 0
        if intent == 'Repeat' and not self.last_text:
            return self.say(self.line('LooseRepeat'), portuguese, r)
        if intent in ('Agree', 'Refuse'):
            line = self.answer_to_last('Yes' if intent == 'Agree' else 'No')
            if line and (r['score'] >= .5 or len(text.split()) <= 5):  # a long sentence is rarely just a yes
                return self.say(line, portuguese, r)
        if intent == 'Greeting' and self.told_about_care:
            self.told_about_care = False
            return self.say(self.line('Remember1'), portuguese, r)
        if intent in ('Hunger', 'Sleep', 'Medicine'):
            self.told_about_care = True
        if intent == 'Repeat':
            return self.repeat(portuguese, r)
        self.say(self.next_line(intent, message, portuguese), portuguese, r)
        self.fill('{result}', (result or '').replace('.', ',' if portuguese else '.'))
        return self.last, self.fill('{name}', self.name or ''), r

    def talking_about(self, message):
        """The topic of her last line. When that line had none and the player says "it", the one before."""
        if self.last and self.last['intent'] in self.brain.intents:
            return self.last['intent']
        return self.notes.last_topic(self.brain.intents, 2) if self.brain.note_rules.pointers.search(fold(message)[0]) else None

    def in_context(self, message, intent, score, fact, portuguese):
        """(topic, words that go in the line) when the answer is in what the player said before, or None."""
        notes, rules, search = self.notes, self.brain.note_rules, fold(message)[0].strip()
        text = plain(message)
        if LAUGHS.search(text) or intent == 'GoodNews' and not NOT_GOOD.search(text):
            notes.sad_until = 0
        sad = notes.turn <= notes.sad_until
        sure = intent != 'Unknown' and score >= (SURE_ON_A_SAD_DAY if sad and '?' not in message else SURE)
        if intent == 'Sadness':
            notes.sad_until = max(notes.sad_until, notes.turn + (STILL_SAD - 1 if score >= SURE else 1))
        if rules.and_you.search(fold(message.replace('é ', 'eh '))[0].strip()):
            if notes.last_topic(('NotedFavorite', 'Likes'), 1) and self.detail('Likes', notes.said[-1][1]):  # "my favorite color is green" "and yours?"
                return 'Likes', {}, notes.said[-1][1]
            return 'AndYou', {}
        if rules.your_favorite.search(search):
            said = next((text for _, text, _ in reversed(notes.said[-3:]) if self.detail('Likes', text)), None)
            if said:
                return 'Likes', {}, said
        if self.asked_before(message, intent):
            return 'Again', {}
        if intent == 'GoodNews' and sad:  # "i couldn't even eat"
            return 'StillSad', {}
        if intent == 'Greeting' and not notes.last_topic(('Goodbye', 'Greeting'), 5):
            plan = notes.to_bring_up(portuguese, 'plan')
            if plan:
                return 'RecallPlan', self.words(plan, portuguese)
        someone, pointer = notes.someone(), notes.pointer
        them = someone and notes.it(someone, portuguese)
        known = someone and someone['turn'] == notes.turn  # this message is about them
        if fact and fact['kind'] == 'named' and fact['who'] in notes.gone:
            return 'AskedGone', self.words(fact, portuguese)
        if known and pointer and someone['who'] in notes.gone and (intent != 'Sadness' or score < SURE_ABOUT_THEM and not BAD_NEWS.search(text)):
            if '?' in message or QUESTION.search(text):
                return ('AskGone', {'it': them}) if them else ('StillSad', {})
            return 'StillSad' if BAD_NEWS.search(text) or intent in LISTENS else 'AboutGone', {}
        if known and them and pointer and rules.and_them.search(search) and not someone['many']:  # "what do you think of her?"
            return 'AskThem', {'it': them}
        if intent in LISTENS and not (intent == 'Worry' and fact and fact['kind'] == 'job'):
            return None
        asks = '?' in message
        if self.last and self.last['intent'] == 'NotedPet' and not asks and score < NOT_JUST_A_NAME:
            name = notes.just_a_name(message)
            if name and not NOT_A_NAME.fullmatch(plain(name['value'])):
                fact = notes.keep(name)
        if known and them and someone['well']:
            return 'AboutThemWell', {'it': them}
        if known and them and someone['sick'] and not someone['many'] and not fact:
            notes.sad_until = max(notes.sad_until, notes.turn + 1)
            return 'AboutThemSick', {'it': them}
        if known and them and rules.proud.search(search) and not NOT_GOOD.search(text) and (pointer or fact is None):
            return 'AboutThemGood', {'it': them}
        mean = known and not someone['animal'] and rules.unkind.search(search)
        bad = 'AboutThemMean' if mean else 'AboutThemBad' if BAD_NEWS.search(text) else None
        if bad and known and them and not asks and not someone['many'] and intent in NOTED_TOO and not fact and not SAYS_YOU.search(text) and not LAUGHS.search(text):
            notes.sad_until = max(notes.sad_until, notes.turn + 1)
            return bad, {'it': them}
        about_them = pointer and pointer.start() == 0 and intent in KIND_WORDS and not SAYS_YOU.search(text)  # "she said sorry" is no apology to Lume
        if not about_them and self.detail(intent, message) and (sure or not sad) and not (fact and fact['kind'] in ('named', 'pet', 'favorite')) and not (intent == 'Worry' and fact and fact['kind'] == 'job'):
            return None
        if fact and notes.speakable(fact, portuguese) and (not sure or fact['kind'] in ALWAYS_NOTED or intent in NOTED_TOO):
            return 'Noted' + fact['kind'].capitalize() + ('s' if fact['many'] else ''), self.words(fact, portuguese)
        kind = kind_of(message, self.brain.common_words)[0]
        if intent in (QUICK_TOPICS | KIND_WORDS) - {'Unknown'} and not (pointer and pointer.start() == 0) or intent != 'Unknown' and (SAYS_YOU.search(text) and not asks or intent not in NOTED_TOO and notes.last_topic((intent,), 1)):
            them = None  # "she thinks you're funny" is about Lume, "do you think she's right?" is not
        starts = pointer and pointer.start() == 0 or known and notes.find('named', someone['who'])
        if them and known and someone['who'] not in notes.gone and kind != 'Heavy' and (not sure or about_them or score < SURE_ABOUT_THEM and (starts or asks)):
            if asks or kind[:3] == 'Ask':
                return ('AskThem', {'it': them}) if pointer and kind in ('AskHer', 'AskIf') and not someone['many'] else None
            if kind == 'Order':
                return None
            if someone['many']:
                return ('AboutPets', {}) if someone['animal'] else None
            if bad:
                notes.sad_until = max(notes.sad_until, notes.turn + 1)
                return bad, {'it': them}
            return 'AboutPet' if someone['animal'] else 'AboutPerson', {'it': them}
        if sure or kind not in TALKS:
            return None
        if sad and kind not in ('TellsGood', 'TellsHer') and intent not in KIND_WORDS:
            return 'StillSad', {}
        if notes.last_topic(('Left',), 1):
            return 'Stayed', {}
        topic = notes.last_topic(self.brain.intents, 1)
        if topic and intent == 'Unknown' and topic not in QUICK_TOPICS and notes.said and rules.pointers.search(fold(message.replace('é ', 'eh '))[0].strip()):
            both = self.brain.classify(notes.said[-1][1] + ' ' + message, topic)
            if both['guess'] == topic and both['score'] >= SURE:
                return topic, {}
        note = kind in ('Tells', 'Word', 'Unknown') and notes.turn - self.brought_up >= BRINGS_UP_EVERY and notes.to_bring_up(portuguese)
        if note:
            self.brought_up = notes.turn
            return 'Recall' + note['kind'].capitalize(), self.words(note, portuguese)
        return None

    def detail(self, intent, message):
        """She has a new line about something in this message."""
        text = plain(clean(message))
        return any(l['when'] and l['id'] not in self.said and re.search(rf"\b(?:{l['when']})\b", text) for l in self.brain.lines if l['intent'] == intent and not l['parent'])

    def words(self, fact, portuguese):
        fact['used'] = True
        return {'x': fact['value'], 'who': self.notes.who(fact, portuguese)}

    def remember(self, kind, who, portuguese):
        """The answer to "what's my cat's name?" or "what do you know about me?"."""
        notes = self.notes
        if kind == 'all':
            facts = [notes.tell(f, portuguese) for f in notes.facts if notes.speakable(f, portuguese) and not notes.owners(f) & notes.gone]
            if self.name:
                facts.append(notes.rules.say['name']['pt' if portuguese else 'en'].replace('{x}', self.name))
            return ('AskedAll', {'facts': '. '.join(facts[-3:])}) if facts else None
        if who in notes.gone and kind != 'named':
            return 'StillSad', {}
        if kind in ('justSaid', 'told'):
            said = notes.message_about(who) if kind == 'told' else notes.said[-1][1] if notes.said else None
            if not said or NOT_REPEATED.search(plain(said)) or HEAVY.search(plain(said)):
                return 'AskedNothing', {}
            said = ' '.join(said.split())
            if len(said) > LONGEST_QUOTE:
                said = said[:LONGEST_QUOTE].rsplit(' ', 1)[0] + '...'
            person = notes.person(who) if who else None
            return 'AskedTold' if who else 'AskedJustSaid', {'said': said.rstrip('.'), 'it': person and notes.it(person, portuguese) or '', 'who': person and notes.who(person, portuguese) or ''}
        fact = notes.find(kind, who or None) or kind == 'like' and notes.find('favorite')
        if not fact or not notes.speakable(fact, portuguese):
            return 'AskedNothing', {}
        return 'AskedGone' if who in notes.gone else 'Asked' + fact['kind'].capitalize(), self.words(fact, portuguese)

    def asked_before(self, message, intent):
        """The player keeps asking the same thing."""
        if '?' not in message or intent in QUICK_TOPICS | ASKED_AGAIN_ON_PURPOSE and intent != 'Unknown':
            return False
        question = self.brain.reader.vector(message)
        times = sum(topic == intent and alike(question, self.brain.reader.vector(q)) >= SAME_QUESTION for topic, q in self.questions)
        self.questions = (self.questions + [(intent, message)])[-20:]
        return times >= ASKED_TOO_OFTEN

    def echoes(self, text):
        """A short question that repeats a word she just said: "the fan spins faster?"."""
        words, before = text.split(), plain(self.notes.said[-1][1]).split() if self.notes.said else []
        words = [w for w in words if w not in before]  # the player said it first
        return len(text.split()) <= 5 and any(len(w) > 3 and w not in self.brain.common_words and w in plain(self.last_text or '').split() for w in words)

    def fill(self, mark, words):
        self.last_text = self.last_text.replace(mark, words)
        return self.last_text

    def repeat(self, portuguese, reading):
        """The repeated line stays the last one, so it can still be answered. If that did not help, she explains herself instead."""
        if self.repeated:
            said = self.say(self.next_line('Explain'), portuguese, reading)
            self.repeated = True
            return said
        self.repeated = True
        line = self.next_line('Repeat')
        return line, line['pt' if portuguese else 'en'].replace('{last}', self.last_text.replace('"', "'")), reading

    def next_line(self, intent, message=None, portuguese=False):
        """First a line written for a detail of the message (its "when" words), then the general ones."""
        options = [l for l in self.brain.lines if l['intent'] == intent and not l['parent'] and l['id'] != 'Unsure1']
        if message:
            text = plain(clean(message))
            new = [l for l in options if l['id'] not in self.said]
            detail = [l for l in new if l['when'] and re.search(rf"\b(?:{l['when']})\b", text)]
            changed, again = ([l for l in new if l['after'] and (intent in l['after']) == same and self.follows(l, same)] for same in (False, True))
            if changed or detail or again:
                return self.next_of(changed or detail or again, message, portuguese)
        in_order = intent in ('Sadness', 'MyName', 'Math')  # sad messages always get "i'm sorry" first
        return self.next_of([l for l in options if not l['when'] and not l['after']], None if in_order else message, portuguese)

    def follows(self, line, same):
        """This line was written for after certain topics: "earlier you were nice to me"."""
        if line['intent'] == 'AndYou':
            return self.notes.last_topic(line['after'], 2)
        return self.notes.had(line['after'], AGAIN_AFTER if same else 1)

    def next_of(self, options, message=None, portuguese=False):
        """The line not said yet that shares the most words with the message, or simply the next one."""
        if all(l['id'] in self.said for l in options):
            self.said -= {l['id'] for l in options}
        options = [l for l in options if l['id'] not in self.said]
        line = options[0]
        if message:
            said = self.brain.reader.vector(message)
            line = max(options, key=lambda option: alike(said, self.brain.vector(option, 'pt' if portuguese else 'en')))
        self.said.add(line['id'])
        return line

    def support(self, portuguese, reading):
        """Out of character: where to find help. Never mixed with jokes or follow-ups."""
        self.unsure = 0
        return self.say(self.line('Crisis2' if self.last and self.last['id'] == 'Crisis1' else 'Crisis1'), portuguese, reading)

    def say(self, line, portuguese, reading):
        self.last, self.last_text, self.repeated = line, line['pt' if portuguese else 'en'], False
        return line, self.last_text, reading
