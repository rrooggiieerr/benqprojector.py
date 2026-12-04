# BenQ projector quirks

During the development of this Python library for BenQ projectors I learned that the folks at BenQ are not very strict with following their own interface specifications. This document documents the findings made while developing and using the library.

## Command prompt

Connections using the serial port use a command prompt `>` while connections using the integrated network interface don't use a command prompt.

## Command echo

Some models don't echo the command, like the **X3000i** which returns an empty line.

The **W1100** echos the `*bri=?#` command twice while echoing the other commands once, as it should.

## Invalid command response

Some models don't follow the `*<key>=<value>#` response format for all commands or the format differs if the projector is on versus off. For instance the **W1110** returns `DIRECTPOWER=OFF#` instead of `*DIRECTPOWER=OFF#` when the projector is off but the expected `*DIRECTPOWER=ON#` if the projector is on.

## Model name

Some projectors do not support the modelname command, the **W1000** for instance returns `*Illegal format#` instead.

Not all projector models return the modelname when the projector is turned off. The **W1070/W1250** returns `*Block item#`.

Some projectors only return the model name without the modelname command prefixed. **W700** returns `W700` instead of the expected `*MODELNAME=W700#`.

## Different response when on vs off

The `modelname` command on the **W700** does not contain a newline between the command echo and the actual response when the projector is off. The response is `>*modelname=?#w700`

The **W2000** returns a different modelname when the projector is turned off then when the projector is turned on. I returns `W1110` when turned off and `W2000` when turned on.

## Miscellaneous 

The **W1100** `ltim`, `bri`, `con`, `color` and `sharp` command response does include spaces and does not end with `#`. `*LTIM= 1383` returns instead of the expected `*LTIM=1383#`. Similar for the other commands.

the **W1110** uses the `menu_positions` value `cen` to position the menu in the center of the screen, while for the **X3000i** the required value is `center`.

## Absolute values

Most projectors only accept `+` and `-` for numeric settings like `bri` or `sharp`. The **TK710** also accepts an absolute value, like `*sharp=10#`. Model files list such commands and their ranges under `value_ranges`.

The **TK710** applies an absolute `hkeystone` or `vkeystone` value without a response, while `+` and `-` are answered, so for an absolute value the library waits one second for a response before it reads the value back. Waiting for the prompt clears a late response first. Model files list such commands under `unconfirmed_commands`.

Without a command prompt a late or echoed response can't be told apart from the read-back, so `set_value` only works on connections with a prompt; `supports_absolute_value` tells whether it does.
