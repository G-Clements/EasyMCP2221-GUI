

	2. I2C
		a. This might be the most involved part of the project.
		b. Each slave device configuration can be saved to a file.
			i. Configs can be quickly switched using a drop down menu.
			ii. Intended to switch between i2c slave devices.
		c. There will be a list of sixteen commands that can be sent.
			i. Each command can be two different mode types.
			ii. Direct mode
				1) Write: device addr, then a selectable amount of data
					a) Create customizable data fields to convert real units into hex values.
				2) Read: device addr, then number of bytes to read.
			iii. Register mode
				1) Write: device addr, register, then a selectable amount of data.
					a) Also use customizable data fields.
				2) Read: device addr, register, number of bytes to read.
					a) Make a scrollable table to view data
					b) User assignable labels for the data
					c) Format multi-byte data
						Selectable endianess
		d. Support signed values, bit fields, scaling, and units for read results.
		e. Validate addresses, byte values, read lengths, and conversion ranges before sending.
		f. Allow configurable register address widths and clarify repeated-start behavior.
		g. Improve diagnostics and transaction history.
			i. Show useful bus errors and timestamps.
			ii. Allow transactions to be repeated or exported.
		h. Allow a discovered device address to be selected, with warnings about potentially disruptive scans.
		i. Allow profile import and export, and warn before overwriting unsaved changes.

