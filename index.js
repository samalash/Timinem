const fs = require('fs');
const { Client, Collection, Intents } = require('discord.js');
const { clientId, guildId, token } = require('./config.json');

const myIntents = new Intents();
myIntents.add(Intents.FLAGS.GUILD_MESSAGES, Intents.FLAGS.GUILD_VOICE_STATES, Intents.FLAGS.GUILDS);
const client = new Client({ intents: myIntents });




client.commands = new Collection();
const commandFiles = fs.readdirSync('./commands').filter(file => file.endsWith('.js'));

for (const file of commandFiles) {
	const command = require(`./commands/${file}`);
	// Set a new item in the Collection
	// With the key as the command name and the value as the exported module
	client.commands.set(command.data.name, command);
}

client.once('ready', () => {
	console.log('-----------------------------------------------------\nReady!');
	client.user.setActivity("music and stuff", { type: "PLAYING" });
});

/*
const queueStuff = {
    "queue": new Map(),
    "serverQueue": 0
}
*/

//export const queueStuff = {
//    queue: new Map()
//}
/*
module.exports = {
    queue: new Map()
}
*/


//const serverQueue = queue.get(message.guild.id);
//const serverQueue = 0;


const ytdl = require('ytdl-core');



client.on('interactionCreate', async interaction => {
	if (!interaction.isCommand()) return;

	const command = client.commands.get(interaction.commandName);

	if (!command) return;

	try {
		await command.execute(interaction);
	} catch (error) {
		console.error(error);
		await interaction.reply({ content: 'There was an error while executing this command!', ephemeral: true });
	}
});


client.login(token);