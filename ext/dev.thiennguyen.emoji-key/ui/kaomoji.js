// Kaomoji by mood: its name in English and Vietnamese, the words that find it,
// and the faces. Written by hand. One mood a line, each line JSON: src/mine.rs
// reads the faces from here, and lets nothing else that has letters be typed.
export const KAOMOJI = [
  ["Happy", "Vui", "hihi, hehe, haha, kaka, cười, vui, vui quá, sướng, smile, happy, laugh, yay, :), :)), ^^", ["(^_^)", "(＾▽＾)", "(◕‿◕)", "(´▽`)", "(≧▽≦)", "(¬‿¬)", "ヽ(・∀・)ﾉ", "(•‿•)", "(* ^ ω ^)", "(o^▽^o)", "\\(^o^)/", "(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧"]],
  ["Love", "Yêu", "yêu, yêu quá, thương, iu, tim, thích, mê, love, heart, <3, crush", ["(♥‿♥)", "(´∀｀)♡", "(づ￣ ³￣)づ", "♡(˃͈ ˂͈ )", "(｡♥‿♥｡)", "( ˘ ³˘)♥", "(◍•ᴗ•◍)❤", "♡＾▽＾♡", "(灬º‿º灬)♡"]],
  ["Hug", "Ôm", "ôm, ôm cái, thương, an ủi, hug, comfort", ["(つ≧▽≦)つ", "(づ｡◕‿‿◕｡)づ", "⊂(◉‿◉)つ", "(っ´▽`)っ", "(⊃｡•́‿•̀｡)⊃", "༼ つ ◕_◕ ༽つ"]],
  ["Sad", "Buồn, khóc", "huhu, hic, buồn, buồn quá, khóc, tủi thân, sad, cry, :(, t_t, :'(", ["(T_T)", "(╥﹏╥)", "(ಥ﹏ಥ)", "(；ω；)", "(｡•́︿•̀｡)", "(っ˘̩╭╮˘̩)っ", "(；﹏；)", "(ノ_<。)", "(╯︵╰,)", "｡ﾟ(ﾟ´Д｀ﾟ)ﾟ｡", "(´;︵;`)"]],
  ["Angry", "Giận", "giận, bực, bực mình, tức, cáu, điên, dỗi, angry, mad, >:(", ["(╬ Ò﹏Ó)", "(ಠ_ಠ)", "(｀皿´)", "(¬_¬)", "(ง'̀-'́)ง", "(눈_눈)", "ヽ(｀Д´)ﾉ", "(ᗒᗣᗕ)՞", "(；￣Д￣)"]],
  ["Table flip", "Lật bàn", "lật bàn, điên, tức quá, hết chịu nổi, bực, flip, table, tableflip", ["(╯°□°)╯︵ ┻━┻", "(ノಠ益ಠ)ノ彡┻━┻", "(┛◉Д◉)┛彡┻━┻", "┬─┬ノ( º _ ºノ)", "(ノ°Д°)ノ︵┻━┻"]],
  ["Shrug", "Chịu", "chịu, chịu thua, kệ, bó tay, cạn lời, không biết, hổng biết, shrug, whatever, idk", ["¯\\_(ツ)_/¯", "┐(￣ヘ￣)┌", "╮(︶▽︶)╭", "ヽ(ー_ー )ノ", "┐( ˘_˘ )┌", "(・_・ヾ", "(￣_￣)・・・"]],
  ["Shy", "Ngại", "ngại, ngại quá, xấu hổ, quê, shy, blush, embarrassed", ["(⁄ ⁄•⁄ω⁄•⁄ ⁄)", "(//▽//)", "(*/ω＼)", "(„ಡωಡ„)", "(⸝⸝> ᴗ•⸝⸝)", "(〃▽〃)"]],
  ["Surprised", "Bất ngờ", "ơ, ủa, hả, sốc, hết hồn, trời ơi, omg, wow, surprised, shock, o_o, :o", ["(⊙_⊙)", "(°ロ°) !", "Σ(°△°|||)", "w(°ｏ°)w", "(⊙_☉)", "(・□・;)", "╰(°□°)╯"]],
  ["Tired, sleepy", "Mệt, buồn ngủ", "mệt, mệt quá, đuối, oải, buồn ngủ, ngủ, ngủ ngon, zz, tired, sleep, sleepy", ["(－_－) zzZ", "(∪｡∪)｡｡｡zzZ", "(x_x)", "(＃＞＜)", "(。-ω-)zzz", "(⇀‸↼‶)", "(´-ω-`)"]],
  ["Cheer", "Cố lên", "cố lên, quyết tâm, chiến, đỉnh, chúc mừng, quẩy, cheer, fight, party, dance, \\o/", ["(ง •̀_•́)ง", "ᕦ(ò_óˇ)ᕤ", "٩(◕‿◕)۶", "(•̀ᴗ•́)و", "♪┏(・o･)┛♪", "ヾ(⌐■_■)ノ♪", "\\(★ω★)/"]],
  ["Cool", "Ngầu", "ngầu, ngầu quá, chất, cool, sunglasses, deal with it, 8)", ["(⌐■_■)", "(▀̿Ĺ̯▀̿ ̿)", "( •_•)>⌐■-■", "(￣ω￣)", "( ͡° ͜ʖ ͡°)"]],
  ["Thanks", "Cảm ơn, xin lỗi", "cảm ơn, cám ơn, xin lỗi, dạ, vâng, làm ơn, thanks, sorry, bow, please", ["m(_ _)m", "(シ_ _)シ", "(人・ω・)", "<(_ _)>", "(⁎˃ᆺ˂)", "(๑•́ㅿ•̀๑)"]],
  ["Animals", "Động vật", "mèo, chó, gấu, thỏ, cá, heo, boss, animal, cat, dog, bear, bunny, fish, pig", ["(=^･ω･^=)", "ฅ^•ﻌ•^ฅ", "(=①ω①=)", "ʕ•ᴥ•ʔ", "ʕ·͡ᴥ·ʔ", "U・ᴥ・U", "(U・x・U)", "(・x・)", "( ´(00)`)", "<°)))彡", "(•ө•)♡"]],
];
