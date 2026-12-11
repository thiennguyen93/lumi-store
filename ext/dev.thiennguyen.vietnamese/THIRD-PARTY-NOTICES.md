# Third-party notices

Lumi Gõ tiếng Việt is free software under the GNU General Public License,
version 2 or (at your option) any later version — see `LICENSE`. It is built
on the work below.

## Gõ Nhanh

The typing engine is the core of Gõ Nhanh
(https://github.com/khaphanspace/gonhanh.org), used under the BSD 3-Clause
License below. The name Gõ Nhanh is its contributors'; this extension is
not endorsed by them. The copy in `vendor/gonhanh-core` is modified: its word
lists are sorted into static arrays at build time instead of being parsed on
first use (`vendor/gonhanh-core/README.md`).

```
BSD 3-Clause License

Copyright (c) 2025, Gõ Nhanh Contributors

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## The Vietnamese word list

The engine carries a list of Vietnamese syllables (`core/src/data/dictionaries/vi.dic`
in Gõ Nhanh), which comes from the hunspell-vi dictionaries
(https://github.com/1ec5/hunspell-vi). Those were converted by László Németh
from the GNU Aspell Vietnamese dictionary
(https://ftp.gnu.org/gnu/aspell/dict/vi/), whose word list is by Hồ Ngọc Đức
and is distributed under the GNU General Public License. That is why this
extension is distributed under the GPL too.
