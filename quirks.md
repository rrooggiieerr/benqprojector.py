# BenQ projector quirks

During the development of this Python library for BenQ projectors I learned that the folks at BenQ are not very strict with following their own interface specifications. This document gives an overview of the quirks that can be expected, with examples of models that show them. The details are in the linked issues of [benqprojector.py](https://github.com/rrooggiieerr/benqprojector.py/issues) (`lib#`) and [homeassistant-benqprojector](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues) (`ha#`), and in the `tests/test_<model>.py` files, which simulate them.

## Command prompt

Connections using the serial port use a command prompt `>` while connections using the integrated network interface don't use a command prompt. Serial to network bridges pass the prompt on, as they connect to the serial port.

Not all projectors send the prompt the same way. The **W2700** only answers an empty line with the prompt in standby ([ha#67](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/67)), the **W700** sends a null byte after it, `>\x00` ([lib#26](https://github.com/rrooggiieerr/benqprojector.py/issues/26)).

The **W5700** also only answers an empty line with the prompt in standby. When it's on, it ignores the command after an empty line that was sent separately. Commands sent as specified, `<CR>*pow=?#<CR>`, always work ([lib#58](https://github.com/rrooggiieerr/benqprojector.py/pull/58)).

The **TK800M** answers `*Illegal format#` when the empty line and the command arrive together, as specified, `<CR>*pow=?#<CR>`. It accepts the command when it's sent after the prompt the projector answers the empty line with ([lib#77](https://github.com/rrooggiieerr/benqprojector.py/issues/77)).

## Command echo

Some models don't echo the command, like the **X3000i** which returns an empty line. The **W4000i** on its integrated network interface doesn't echo at all ([lib#24](https://github.com/rrooggiieerr/benqprojector.py/issues/24)).

The **W1100** echos the `*bri=?#` command twice while echoing the other commands once, as it should ([lib#5](https://github.com/rrooggiieerr/benqprojector.py/issues/5)).

## Line endings

The line endings differ between models, for this reason a response line ends with either `#` or `\n`:

| Example | Received |
|---|---|
| As specified, **W2700** | `>*pow=?#\r\r\n*POW=ON#\r\n` |
| `\r` only, **W4100i** ([ha#64](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/64)) | `*POW=ON#\r` |
| Nothing after `#`, **W4000i** ([lib#24](https://github.com/rrooggiieerr/benqprojector.py/issues/24)) | `*POW=ON#` |
| No `#`, **W1100** ([lib#5](https://github.com/rrooggiieerr/benqprojector.py/issues/5)) | `*LTIM= 1383\r\n` |

## Invalid command response

Some models don't follow the `*<key>=<value>#` response format for all commands or the format differs if the projector is on versus off. For instance the **W1110** returns `DIRECTPOWER=OFF#` instead of `*DIRECTPOWER=OFF#` when the projector is off but the expected `*DIRECTPOWER=ON#` if the projector is on.

The **W4000i** (HT4550i) returns an extra equals sign in `*LED==ON#` ([ha#81](https://github.com/rrooggiieerr/homeassistant-benqprojector/pull/81)).

The **W1100** `ltim`, `bri`, `con`, `color` and `sharp` command response does include spaces and does not end with `#`. `*LTIM= 1383` returns instead of the expected `*LTIM=1383#` ([lib#5](https://github.com/rrooggiieerr/benqprojector.py/issues/5)).

The error responses are not written the same way either, `*Unsupported item#`, `*Unsupported Item#` on the **W4100i** ([ha#64](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/64)) and `*Unsupporteditem#` on the **W2700** ([ha#67](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/67)).

## Model name

Some projectors do not support the modelname command, the **W1000** for instance returns `*Illegal format#` instead.

Not all projector models return the modelname when the projector is turned off. The **W1070/W1250** returns `*Block item#`.

Some projectors only return the model name without the modelname command prefixed. **W700** returns `W700` instead of the expected `*MODELNAME=W700#`.

## Different response when on vs off

The `modelname` command on the **W700** does not contain a newline between the command echo and the actual response when the projector is off. The response is `>*modelname=?#W700`

The **W2000** returns a different modelname when the projector is turned off then when the projector is turned on. It returns `W1110` when turned off and `W2000` when turned on.

In standby some projectors block commands which work when on, the **W4100i** even answers `*pow=?#` with `*Block item#`. It also drops the first byte it receives in standby, the leading `<CR>` of the specified `<CR>*pow=?#<CR>` absorbs it ([ha#64](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/64)).

## Power

Switching takes time and isn't always reported right away. The **W2700** still reports `*POW=ON#` for a while after `*pow=off#` ([ha#67](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/67)), as does the **W5700**, for about 13 seconds. After that it's silent for 85 to 100 seconds while cooling down, and for about 33 seconds while warming up ([lib#58](https://github.com/rrooggiieerr/benqprojector.py/pull/58)). The **W4100i** needs `*pow=off#` twice, as the projector asks for a confirmation ([ha#64](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/64)).

## Miscellaneous

The **W1110** uses the `menu_positions` value `cen` to position the menu in the center of the screen, while for the **X3000i** the required value is `center`.

Not all commands and modes in the documentation or configuration are supported. The **W1110** and **MS521PTS537** open and close the menu, but answer `*menu=?#` with `*Unsupported item#`. The **W4100i** doesn't support the SmartEco lamp mode, `lampm=seco` ([ha#64](https://github.com/rrooggiieerr/homeassistant-benqprojector/issues/64)).
